from __future__ import annotations

from typing import Any, Literal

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


class ImportSentenceRequest(BaseModel):
    sentence: str = Field(..., min_length=1, max_length=1000)
    meaning: str = Field(default="", max_length=2000)
    category: Literal["일상 영어", "비즈니스 영어", "여행 영어", "기타"] = "일상 영어"


class SentenceResponse(BaseModel):
    id: int
    sentence: str
    meaning: str
    category: str
    is_graduated: bool
    graduated_at: str | None
    created_at: str
    updated_at: str


class ImportSentenceResponse(BaseModel):
    sentence: SentenceResponse
    created: bool


class StoryTurn(BaseModel):
    speaker: str
    text: str
    translation: str
    sentence_id: int | None = None


class DailyStoryResponse(BaseModel):
    story_date: str
    title: str
    context: str
    turns: list[StoryTurn]
    created_at: str
