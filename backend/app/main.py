from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from . import db, sentence_services, services
from .story_scheduler import daily_story_loop
from .schemas import (
    DailyStoryResponse,
    ImportSentenceRequest,
    ImportSentenceResponse,
    ImportWordsRequest,
    ImportWordsResponse,
    QuizAnswerRequest,
    QuizAnswerResponse,
    QuizWordResponse,
    SentenceResponse,
    UpdateGraduationRequest,
    WordResponse,
    WrongNoteResponse,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.ensure_database()
    story_task = asyncio.create_task(daily_story_loop())
    try:
        yield
    finally:
        story_task.cancel()
        with suppress(asyncio.CancelledError):
            await story_task


app = FastAPI(title="Agentic Voca API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/words/import", response_model=ImportWordsResponse)
def import_words(request: ImportWordsRequest) -> ImportWordsResponse:
    try:
        payload = services.import_words(request.raw_text)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return ImportWordsResponse(**payload)


@app.get("/api/words", response_model=list[WordResponse])
def list_words(
    include_graduated: bool = Query(False),
    only_graduated: bool = Query(False),
) -> list[WordResponse]:
    return [
        WordResponse(**word)
        for word in services.get_words(
            include_graduated=include_graduated,
            only_graduated=only_graduated,
        )
    ]


@app.patch("/api/words/{word_id}/graduation", response_model=WordResponse)
def update_graduation(word_id: int, request: UpdateGraduationRequest) -> WordResponse:
    try:
        word = services.set_word_graduation(word_id, request.is_graduated)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return WordResponse(**word)


@app.delete("/api/words/{word_id}")
def delete_word(word_id: int) -> dict[str, bool]:
    deleted = services.remove_word(word_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Word not found.")
    return {"deleted": True}


@app.get("/api/wrong-notes", response_model=list[WrongNoteResponse])
def wrong_notes(include_graduated: bool = Query(False)) -> list[WrongNoteResponse]:
    return [
        WrongNoteResponse(**note)
        for note in services.get_wrong_notes(include_graduated=include_graduated)
    ]


@app.get("/api/quiz/next", response_model=QuizWordResponse | None)
def next_quiz() -> QuizWordResponse | None:
    word = services.get_next_quiz_word()
    return QuizWordResponse(**word) if word else None


@app.post("/api/quiz/answer", response_model=QuizAnswerResponse)
def answer_quiz(request: QuizAnswerRequest) -> QuizAnswerResponse:
    try:
        result = services.grade_quiz_answer(
            word_id=request.word_id,
            user_answer=request.user_answer,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return QuizAnswerResponse(**result)


@app.post("/api/sentences/import", response_model=ImportSentenceResponse)
def import_sentence(request: ImportSentenceRequest) -> ImportSentenceResponse:
    try:
        payload = sentence_services.import_sentence(
            request.sentence, request.meaning, request.category
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Sentence import failed")
        raise HTTPException(
            status_code=502, detail="문장을 저장하지 못했습니다. 한국어 뜻을 직접 입력하거나 잠시 후 다시 시도해주세요."
        ) from exc
    return ImportSentenceResponse(**payload)


@app.get("/api/sentences", response_model=list[SentenceResponse])
def list_sentences(
    include_graduated: bool = Query(False),
    only_graduated: bool = Query(False),
) -> list[SentenceResponse]:
    return [
        SentenceResponse(**sentence)
        for sentence in db.list_sentences(include_graduated, only_graduated)
    ]


@app.patch("/api/sentences/{sentence_id}/graduation", response_model=SentenceResponse)
def update_sentence_graduation(
    sentence_id: int, request: UpdateGraduationRequest
) -> SentenceResponse:
    sentence = db.update_sentence_graduation(sentence_id, request.is_graduated)
    if sentence is None:
        raise HTTPException(status_code=404, detail="문장을 찾을 수 없습니다.")
    return SentenceResponse(**sentence)


@app.delete("/api/sentences/{sentence_id}")
def delete_sentence(sentence_id: int) -> dict[str, bool]:
    if not db.delete_sentence(sentence_id):
        raise HTTPException(status_code=404, detail="문장을 찾을 수 없습니다.")
    return {"deleted": True}


@app.get("/api/stories/today", response_model=DailyStoryResponse | None)
def today_story() -> DailyStoryResponse | None:
    try:
        story = sentence_services.get_daily_story()
    except Exception as exc:
        logger.exception("Today's story could not be loaded")
        raise HTTPException(
            status_code=502, detail="오늘의 스토리를 준비하지 못했습니다. 잠시 후 다시 시도해주세요."
        ) from exc
    return DailyStoryResponse(**story) if story else None
