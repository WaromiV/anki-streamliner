from __future__ import annotations

import asyncio
import base64
import html
import logging
import os
import re
import unicodedata
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional

import httpx
import subprocess
from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs
from langchain.output_parsers import PydanticOutputParser
from langchain.prompts import PromptTemplate
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from openai import OpenAI

from .models import CardResult, WordCard

logger = logging.getLogger("anki_streamliner.card_service")
logging.basicConfig(level=logging.INFO)

load_dotenv()

# Sarah (premade) — free-tier usable. Library/professional voices (e.g. Hinata j210dv0vWm7fCknyQpbA) 402 on free plans.
DEFAULT_ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL")
ELEVENLABS_MODEL_ID = os.getenv("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")
IMAGE_MODEL_ID = "gpt-image-1-mini"
IMAGE_SIZE = "1024x1024"
ANKI_CONNECT_URL = os.getenv("ANKI_CONNECT_URL", "http://127.0.0.1:8765")
ANKI_CONNECT_VERSION = 6

STYLE_DIRECTIVE = (
    "You are generating images for Japanese study flashcards."
    " Always render a warm, playful illustration reminiscent of irasutoya."
    " Use flat pastel colors with coral pinks, teals, and gentle neutrals."
    " Keep linework clean and thin with a subtle pencil texture."
    " Apply paper-like grain and soft watercolor washes."
    " Compose a centered character with minimal background clutter and floating motion cues."
    " Lighting stays even and diffuse without harsh shadows."
    " Mood must feel cheerful, optimistic, and approachable."
)



def get_openai_api_key() -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY environment variable is not set.")
    return key


def get_elevenlabs_api_key() -> str:
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY environment variable is not set.")
    return key


def slugify_for_filename(*parts: str) -> str:
    raw = "-".join(p for p in parts if p)
    if not raw:
        raw = "item"
    normalized = unicodedata.normalize("NFKD", raw)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug or "item"


def ensure_bold_once(sentence: str, target: str) -> str:
    if not sentence or not target:
        return sentence
    if "<b>" in sentence:
        return sentence
    idx = sentence.find(target)
    if idx == -1:
        return sentence
    return sentence.replace(target, f"<b>{target}</b>", 1)


def strip_html_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)

def furigana_to_kana(text: str) -> str:
    # Anki ruby: <kanji>[reading]. Replace only the kanji run with its reading so kana
    # (particles, okurigana) sitting right before it survive. Drop the optional delimiter space.
    return re.sub(r"\s?[一-鿿㐀-䶿々々ヶ]+\[([^\]]+)\]", lambda m: m.group(1), text)

def normalize_sentence_furigana(text: str, fallback: str) -> str:
    """Ensure furigana markup keeps readings inside emphasis tags while preserving markup."""
    if not text:
        return fallback
    if "[" not in text or "]" not in text:
        return fallback

    def _fix(match: re.Match[str]) -> str:
        leading = match.group(1)
        reading = match.group(2)
        return f"{leading}{reading}</b>"

    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"(<b[^>]*>[^<>]*?)</b>(\[[^\]]+\])", _fix, text)
    return text


def sentence_text_for_tts(text: str, fallback: str) -> str:
    cleaned = furigana_to_kana(text)
    cleaned = strip_html_tags(cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = cleaned.strip()
    if cleaned:
        return cleaned
    cleaned = strip_html_tags(fallback)
    cleaned = html.unescape(cleaned)
    return cleaned.strip() or fallback


def apply_audio_delay(path: Path, delay_ms: int = 200) -> None:
    if not path.exists():
        return
    if path.suffix.lower() not in {'.mp3', '.wav', '.m4a', '.aac', '.flac'}:
        return
    temp_path = path.with_name(f"{path.stem}_tmp{path.suffix}")
    command = [
        'ffmpeg',
        '-hide_banner',
        '-loglevel',
        'error',
        '-y',
        '-i',
        str(path),
        '-af',
        f'adelay={delay_ms}ms|{delay_ms}ms',
        str(temp_path),
    ]
    try:
        subprocess.run(command, check=True)
        temp_path.replace(path)
    except FileNotFoundError:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        logger.warning('ffmpeg not found; skipping audio delay processing.')
    except subprocess.CalledProcessError as exc:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        logger.warning('ffmpeg failed while applying audio delay: %s', exc)

def dedupe_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        cleaned = item.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result


def write_media_file(data: bytes, media_dir: Path, extension: str, *slug_parts: str) -> str:
    filename = f"{slugify_for_filename(*slug_parts)}_{uuid.uuid4().hex[:8]}.{extension}"
    path = media_dir / filename
    path.write_bytes(data)
    return filename


async def anki_invoke(client: httpx.AsyncClient, action: str, **params) -> Optional[object]:
    try:
        response = await client.post(
            ANKI_CONNECT_URL,
            json={"action": action, "version": ANKI_CONNECT_VERSION, "params": params},
        )
    except httpx.HTTPError as exc:
        raise RuntimeError(f"AnkiConnect request failed: {exc}") from exc

    try:
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise RuntimeError(f"Invalid response from AnkiConnect: {exc}") from exc

    error = payload.get("error")
    if error:
        raise RuntimeError(f"AnkiConnect error: {error}")
    return payload.get("result")


class CardService:
    def __init__(
        self,
        *,
        default_generate_audio: bool = True,
        default_generate_images: bool = True,
        auto_import: bool = True,
        default_voice_id: Optional[str] = None,
    ) -> None:
        self.default_generate_audio = default_generate_audio
        self.default_generate_images = default_generate_images
        self.auto_import = auto_import
        self.default_voice_id = default_voice_id or DEFAULT_ELEVENLABS_VOICE_ID
        self._llm_chain: Optional[Runnable] = None

    def _build_llm_chain(self) -> Runnable:
        parser = PydanticOutputParser(pydantic_object=WordCard)
        prompt = PromptTemplate(
            input_variables=["english_word", "user_sentence"],
            partial_variables={"format_instructions": parser.get_format_instructions()},
            template=(
                "You produce JSON for an Anki flashcard based on the Kaishi 1.5k note type.\n"
                "Follow these rules:\n"
                "1. `word` is the most natural Japanese expression for the supplied word.\n"
                "2. `primary_reading` uses kana only. Provide alternate kana readings in `alternate_readings`.\n"
                "3. `romaji` reflects the primary reading.\n"
                "4. `sentence_ja` must contain the word exactly once and wrap it in <b> tags.\n"
                "5. `sentence_furigana` mirrors the sentence but adds bracket-based furigana (例: 日本語[にほんご]) "
                "and keeps the <b> tags around the target word.\n"
                "6. Respect the user provided sentence meaning and tone: {user_sentence}\n"
                "   - If the sentence is Japanese, refine it slightly for naturalness while keeping polite です・ます forms.\n"
                "   - If the sentence is in another language, craft a natural Japanese sentence conveying the same idea.\n"
                "7. Always write the example sentence using standard polite Japanese suited for speaking with a cashier or stranger.\n"
                "   - End sentences with です／ます or similarly polite forms.\n"
                "   - Avoid overly formal honorific or humble keigo (e.g., いたします) unless context demands it.\n"
                "   - Never use plain/casual endings.\n"
                "8. Keep `notes` concise; leave it empty if nothing notable applies.\n"
                "9. Provide a pitch accent description when reasonable (e.g., Heiban (0)).\n"
                "10. `image_prompt` must describe concrete visual elements that match the scene.\n"
                "Return ONLY JSON matching the provided schema.\n"
                "{format_instructions}\n"
                "Vocabulary cue: {english_word}\n"
            ),
        )
        llm = ChatOpenAI(
            api_key=get_openai_api_key(),
            model="gpt-5-mini",
            temperature=1,
        )
        return prompt | llm | parser

    def _get_llm_chain(self) -> Runnable:
        if self._llm_chain is None:
            self._llm_chain = self._build_llm_chain()
        return self._llm_chain

    async def _generate_word_card(self, english_word: str, example_sentence: str) -> WordCard:
        chain = self._get_llm_chain()
        return await chain.ainvoke({"english_word": english_word, "user_sentence": example_sentence})

    async def _synthesize_audio(self, text: str, voice_id: str) -> Optional[bytes]:
        if not text.strip():
            return None

        def _synthesize() -> bytes:
            client = ElevenLabs(api_key=get_elevenlabs_api_key())
            stream = client.text_to_speech.convert(
                voice_id=voice_id,
                model_id=ELEVENLABS_MODEL_ID,
                text=text,
            )
            buffer = bytearray()
            for chunk in stream:
                if chunk:
                    buffer.extend(chunk)
            return bytes(buffer)

        try:
            return await asyncio.to_thread(_synthesize)
        except Exception as exc:
            logger.exception("ElevenLabs synthesis failed: %s", exc)
            return None

    async def _generate_image(self, prompt: str) -> Optional[bytes]:
        if not prompt.strip():
            return None

        def _generate() -> Optional[bytes]:
            client = OpenAI(api_key=get_openai_api_key())
            response = client.images.generate(
                model=IMAGE_MODEL_ID,
                prompt=(
                    f"{prompt}\n\n{STYLE_DIRECTIVE}\n"
                    "Ensure the main character is depicted in that exact illustration style performing the described action."
                ),
                size=IMAGE_SIZE,
            )
            image = response.data[0]
            b64_data = getattr(image, "b64_json", None)
            if b64_data:
                return base64.b64decode(b64_data)
            url = getattr(image, "url", None)
            if url:
                logger.warning("Image API returned a URL instead of base64 (%s); skipping media write.", url)
                return None
            logger.warning("Image API returned no usable image payload.")
            return None

        try:
            return await asyncio.to_thread(_generate)
        except Exception as exc:
            logger.exception("Image generation failed: %s", exc)
            return None


    def _resolve_media_dir(self) -> Path:
        profile = os.getenv("ANKI_PROFILE", "User 1")
        custom_media = os.getenv("ANKI_MEDIA_DIR")
        if custom_media:
            target = Path(custom_media).expanduser()
        else:
            target = Path("~/.local/share/Anki2").expanduser() / profile / "collection.media"
        target.mkdir(parents=True, exist_ok=True)
        return target

    async def add_card(
        self,
        word: str,
        example_sentence: str,
        *,
        generate_audio: Optional[bool] = None,
        generate_images: Optional[bool] = None,
    ) -> CardResult:
        generate_audio = self.default_generate_audio if generate_audio is None else generate_audio
        generate_images = self.default_generate_images if generate_images is None else generate_images

        errors: List[str] = []
        media_files: List[str] = []
        note_id: Optional[int] = None
        llm_payload: Optional[WordCard] = None

        try:
            llm_payload = await self._generate_word_card(word, example_sentence)
        except Exception as exc:
            logger.exception("LLM generation failed for '%s': %s", word, exc)
            errors.append(f"llm: {exc}")
            return CardResult(word=word, fields={}, media=[], note_id=None, errors=errors)

        readings = dedupe_preserve_order([llm_payload.primary_reading] + list(llm_payload.alternate_readings or []))
        reading_display = "・".join(readings)

        sentence = ensure_bold_once(llm_payload.sentence_ja, llm_payload.word)
        sentence_furigana_raw = llm_payload.sentence_furigana or sentence
        sentence_furigana = normalize_sentence_furigana(sentence_furigana_raw, sentence)
        if "<b>" not in sentence_furigana:
            sentence_furigana = ensure_bold_once(sentence_furigana, llm_payload.word)

        media_dir = self._resolve_media_dir()
        voice_id = self.default_voice_id
        word_audio_tag = ""
        sentence_audio_tag = ""

        word_tts_text = (llm_payload.primary_reading or '').strip() or furigana_to_kana(llm_payload.word)
        word_tts_text = strip_html_tags(word_tts_text)
        word_tts_text = html.unescape(word_tts_text).strip() or llm_payload.primary_reading or llm_payload.word
        sentence_tts_text = sentence_text_for_tts(sentence_furigana_raw, sentence)

        if generate_audio:
            word_audio_bytes = await self._synthesize_audio(word_tts_text, voice_id)
            if word_audio_bytes:
                filename = write_media_file(word_audio_bytes, media_dir, "mp3", llm_payload.romaji, llm_payload.word, "word")
                apply_audio_delay(media_dir / filename)
                word_audio_tag = f"[sound:{filename}]"
                media_files.append(filename)
            else:
                errors.append("audio: headword synthesis returned no data.")

            sentence_audio_bytes = await self._synthesize_audio(sentence_tts_text, voice_id)
            if sentence_audio_bytes:
                filename = write_media_file(
                    sentence_audio_bytes,
                    media_dir,
                    "mp3",
                    llm_payload.romaji,
                    llm_payload.word,
                    "sentence",
                )
                apply_audio_delay(media_dir / filename)
                sentence_audio_tag = f"[sound:{filename}]"
                media_files.append(filename)
            else:
                errors.append("audio: sentence synthesis returned no data.")

        image_tag = ""
        if generate_images:
            image_bytes = await self._generate_image(llm_payload.image_prompt)
            if image_bytes:
                filename = write_media_file(
                    image_bytes,
                    media_dir,
                    "png",
                    llm_payload.romaji,
                    llm_payload.word,
                    "image",
                )
                image_tag = f'<img src="{filename}" alt="{html.escape(llm_payload.word)}" />'
                media_files.append(filename)
            else:
                errors.append("image: generation returned no data.")

        fields: Dict[str, str] = OrderedDict(
            [
                ("Word", llm_payload.word),
                ("Word Reading", reading_display),
                ("Word Meaning", llm_payload.english_meaning),
                ("Word Furigana", f"{llm_payload.word}[{reading_display}]" if reading_display else llm_payload.word),
                ("Word Audio", word_audio_tag),
                ("Sentence", sentence),
                ("Sentence Meaning", llm_payload.sentence_en),
                ("Sentence Furigana", sentence_furigana),
                ("Sentence Audio", sentence_audio_tag),
                ("Notes", llm_payload.notes or ""),
                ("Pitch Accent", llm_payload.pitch_accent_html or ""),
                ("Pitch Accent Notes", llm_payload.pitch_accent_notes or ""),
                ("Frequency", llm_payload.frequency_rank or ""),
                ("Picture", image_tag),
            ]
        )

        if self.auto_import:
            anki_client: Optional[httpx.AsyncClient] = None
            try:
                anki_client = httpx.AsyncClient(timeout=30.0)
                await anki_invoke(anki_client, "createDeck", deck=os.getenv("ANKI_DECK_NAME", "MINING"))
                model_fields = await anki_invoke(
                    anki_client,
                    "modelFieldNames",
                    modelName=os.getenv("ANKI_MODEL_NAME", "Kaishi 1.5k"),
                )
                ordered_fields = {}
                if isinstance(model_fields, list):
                    for field_name in model_fields:
                        ordered_fields[field_name] = fields.get(field_name, "")
                    fields_ordered = ordered_fields
                else:
                    fields_ordered = dict(fields)

                note_payload = {
                    "deckName": os.getenv("ANKI_DECK_NAME", "MINING"),
                    "modelName": os.getenv("ANKI_MODEL_NAME", "Kaishi 1.5k"),
                    "fields": fields_ordered,
                    "tags": ["AutoGenerated"],
                    "options": {
                        "allowDuplicate": False,
                        "duplicateScope": "deck",
                        "duplicateScopeOptions": {"deckName": os.getenv("ANKI_DECK_NAME", "MINING")},
                    },
                }
                result = await anki_invoke(anki_client, "addNote", note=note_payload)
                if isinstance(result, int):
                    note_id = result
                else:
                    logger.warning("Unexpected addNote result for '%s': %s", word, result)
            except Exception as exc:
                message = str(exc)
                if "duplicate" in message.lower():
                    logger.info("Skipped duplicate note for '%s': %s", word, message)
                    errors.append("anki: duplicate note skipped.")
                else:
                    logger.exception("Failed to add note to Anki for '%s': %s", word, exc)
                    errors.append(f"anki: {exc}")
            finally:
                if anki_client:
                    await anki_client.aclose()

        return CardResult(
            word=word,
            fields=dict(fields),
            media=media_files,
            note_id=note_id,
            errors=errors,
            llm_payload=llm_payload,
        )
