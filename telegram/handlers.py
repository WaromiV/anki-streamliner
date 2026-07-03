from __future__ import annotations

import json
import logging
from typing import Optional

from aiogram import Router
from aiogram.types import Message
from openai import AsyncOpenAI

from api import CardService

logger = logging.getLogger("anki_streamliner.telegram")

SYSTEM_PROMPT = (
    "You assist learners by extracting a Japanese vocabulary word and its example sentence from the user's message. "
    "Always call the provided `add_card` tool with a JSON object containing two keys: `word` and `sentence`. "
    "If the user supplies multiple sentences, pick the one that best illustrates the word. "
    "If the sentence is missing, infer a short natural sentence based on the user's request. "
    "Do not output anything else besides the tool call."
)

TOOL_DEFINITION = [
    {
        "type": "function",
        "function": {
            "name": "add_card",
            "description": "Schedule creation of a Japanese study card for the provided word and example sentence.",
            "parameters": {
                "type": "object",
                "properties": {
                    "word": {
                        "type": "string",
                        "description": "Single vocabulary item or short phrase the learner wants to study.",
                    },
                    "sentence": {
                        "type": "string",
                        "description": "Example sentence supplied by the learner that illustrates the word.",
                    },
                },
                "required": ["word", "sentence"],
                "additionalProperties": False,
            },
        },
    }
]


def register_handlers(router: Router, card_service: CardService, llm: AsyncOpenAI, orchestrator_model: str = "gpt-4o-mini") -> None:
    @router.message()
    async def handle_message(message: Message) -> None:
        if not message.text:
            await message.answer("Please send text containing the word you want to learn and an example sentence.")
            return

        user_text = message.text.strip()
        try:
            completion = await llm.chat.completions.create(
                model=orchestrator_model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_text},
                ],
                tools=TOOL_DEFINITION,
                tool_choice={"type": "function", "function": {"name": "add_card"}},
            )
        except Exception as exc:
            logger.exception("Orchestrator LLM failed: %s", exc)
            await message.answer("I couldn't parse that request. Please try again in a moment.")
            return

        choice = completion.choices[0].message
        tool_calls = getattr(choice, "tool_calls", None) or []
        if not tool_calls:
            await message.answer("I couldn't identify the word and sentence. Please clarify both in one message.")
            return

        call = tool_calls[0]
        arguments: Optional[str] = getattr(call.function, "arguments", None)
        try:
            payload = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            await message.answer("I couldn't understand the request. Please try rephrasing your message.")
            return

        word = (payload.get("word") or "").strip()
        sentence = (payload.get("sentence") or "").strip()
        if not word or not sentence:
            await message.answer("Please include both the target word and an example sentence.")
            return

        try:
            result = await card_service.add_card(word, sentence)
        except Exception as exc:
            logger.exception("Failed to add card: %s", exc)
            await message.answer("Something went wrong while creating the card. Please try again later.")
            return

        if result.errors:
            status = "Created card with warnings:\n- " + "\n- ".join(result.errors)
        else:
            status = "Card added successfully!"

        summary_lines = [
            status,
            f"Word: {result.fields.get('Word', word)}",
            f"Sentence: {result.fields.get('Sentence Meaning', '')}",
        ]
        if result.note_id:
            summary_lines.append(f"Anki note ID: {result.note_id}")

        await message.answer("\n".join(line for line in summary_lines if line))
