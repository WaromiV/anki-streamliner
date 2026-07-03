from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class WordCard(BaseModel):
    """Structured payload returned by the LangChain parser."""

    source_word: str = Field(..., description="Original English word or phrase supplied in the request.")
    word: str = Field(..., description="Japanese expression to study.")
    primary_reading: str = Field(..., description="Main kana reading.")
    alternate_readings: List[str] = Field(default_factory=list, description="Other kana readings, if any.")
    romaji: str = Field(..., description="Romaji transliteration for the primary reading.")
    english_meaning: str = Field(..., description="Concise English gloss.")
    sentence_ja: str = Field(..., description="Japanese sentence featuring the word (with <b> tags).")
    sentence_furigana: str = Field(
        ...,
        description="Sentence annotated with bracket-based furigana (例: 日本語[にほんご]) and matching <b> tags.",
    )
    sentence_en: str = Field(..., description="English translation of the sentence.")
    notes: Optional[str] = Field(None, description="Usage notes, nuance, or mnemonics.")
    pitch_accent_html: Optional[str] = Field(None, description="Pitch accent markup or description.")
    pitch_accent_notes: Optional[str] = Field(None, description="Supplementary pitch accent commentary.")
    frequency_rank: Optional[str] = Field(None, description="Frequency estimate (e.g., JLPT level, corpus rank, etc.).")
    image_prompt: str = Field(..., description="Concrete prompt for GPT image generation.")


class CardResult(BaseModel):
    word: str
    fields: Dict[str, str]
    media: List[str]
    note_id: Optional[int] = None
    errors: List[str] = Field(default_factory=list)
    llm_payload: Optional[WordCard] = None
