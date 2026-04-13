from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ImportWordsRequest(BaseModel):
    raw_text: str = Field(..., min_length=1)


class ImportWordsResponse(BaseModel):
    added: list[dict[str, Any]]
    skipped: list[str]
    parsed_words: list[str]


class WordResponse(BaseModel):
    id: int
    word: str
    meaning: str
    example: str
    example_translation: str
    is_graduated: bool
    graduated_at: str | None
    correct_count: int
    wrong_count: int
    current_streak: int
    last_result: int | None
    last_quizzed_at: str | None
    created_at: str


class QuizWordResponse(BaseModel):
    id: int
    word: str
    meaning: str
    example: str
    correct_count: int
    wrong_count: int
    current_streak: int
    priority_score: float


class QuizAnswerRequest(BaseModel):
    word_id: int
    user_answer: str = Field(..., min_length=1)


class QuizAnswerResponse(BaseModel):
    is_correct: bool
    feedback: str
    canonical_meaning: str
    updated_stats: dict[str, Any]


class UpdateGraduationRequest(BaseModel):
    is_graduated: bool


class WrongNoteResponse(BaseModel):
    id: int
    word: str
    meaning: str
    example: str
    example_translation: str
    is_graduated: bool
    graduated_at: str | None
    wrong_count: int
    correct_count: int
    last_wrong_answer: str | None
    last_wrong_feedback: str | None
    last_wrong_at: str | None


class GraphResponse(BaseModel):
    nodes: list[dict[str, Any]]
    links: list[dict[str, Any]]
    stats: dict[str, Any]
