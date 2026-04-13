from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from . import db, services
from .schemas import (
    GraphResponse,
    ImportWordsRequest,
    ImportWordsResponse,
    QuizAnswerRequest,
    QuizAnswerResponse,
    QuizWordResponse,
    UpdateGraduationRequest,
    WordResponse,
    WrongNoteResponse,
)

db.ensure_database()

app = FastAPI(title="Agentic Voca API", version="0.1.0")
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


@app.get("/api/graph", response_model=GraphResponse)
def graph() -> GraphResponse:
    payload = services.get_graph_payload()
    return GraphResponse(**payload)
