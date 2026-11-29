from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from . import db
from .openai_client import OpenAIService

WORD_SPLIT_PATTERN = re.compile(r"[\s,]+")
EXAMPLE_MIN_WORD_COUNT = 10
RECENTLY_MASTERED_COOLDOWN_SECONDS = 300


def _example_needs_upgrade(example: str) -> bool:
    words = [item for item in re.split(r"\s+", example.strip()) if item]
    return len(words) < EXAMPLE_MIN_WORD_COUNT


def _word_needs_enrichment(word: dict[str, Any]) -> bool:
    return (
        not str(word.get("example_translation", "")).strip()
        or _example_needs_upgrade(word["example"])
    )


def parse_words(raw_text: str) -> list[str]:
    candidates = WORD_SPLIT_PATTERN.split(raw_text.strip())
    deduped: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        normalized = db.normalize_word(item)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def import_words(raw_text: str) -> dict[str, Any]:
    parsed_words = parse_words(raw_text)
    if not parsed_words:
        return {"parsed_words": [], "added": [], "skipped": []}

    existing = db.get_existing_words(parsed_words)
    new_words = [word for word in parsed_words if word not in existing]
    skipped = [word for word in parsed_words if word in existing]

    added: list[dict[str, Any]] = []
    if new_words:
        ai = OpenAIService()
        cards = ai.generate_word_cards(new_words)
        for card in cards:
            added.append(
                db.insert_word(
                    word=db.normalize_word(card["word"]),
                    meaning=card["meaning"].strip(),
                    example=card["example"].strip(),
                    example_translation=card["example_translation"].strip(),
                )
            )

    return {
        "parsed_words": parsed_words,
        "added": added,
        "skipped": skipped,
    }


def get_words(include_graduated: bool = False, only_graduated: bool = False) -> list[dict[str, Any]]:
    words = db.list_words(include_graduated=include_graduated, only_graduated=only_graduated)
    words_needing_upgrade = [word for word in words if _word_needs_enrichment(word)]

    if words_needing_upgrade:
        ai = OpenAIService()
        upgraded_cards = ai.upgrade_word_cards(
            [
                {
                    "word": word["word"],
                    "meaning": word["meaning"],
                    "example": word["example"],
                }
                for word in words_needing_upgrade
            ]
        )
        for word, card in zip(words_needing_upgrade, upgraded_cards, strict=True):
            db.update_word_example(
                word["id"],
                card["example"].strip(),
                card["example_translation"].strip(),
            )
        words = db.list_words(include_graduated=include_graduated, only_graduated=only_graduated)

    return words


def remove_word(word_id: int) -> bool:
    return db.delete_word(word_id)


def set_word_graduation(word_id: int, is_graduated: bool) -> dict[str, Any]:
    word = db.update_graduation(word_id, is_graduated)
    if not word:
        raise ValueError("Word not found.")
    return word


def get_wrong_notes(include_graduated: bool = False) -> list[dict[str, Any]]:
    notes = db.list_wrong_notes(include_graduated=include_graduated)
    words_needing_upgrade = [word for word in notes if _word_needs_enrichment(word)]

    if words_needing_upgrade:
        ai = OpenAIService()
        upgraded_cards = ai.upgrade_word_cards(
            [
                {
                    "word": word["word"],
                    "meaning": word["meaning"],
                    "example": word["example"],
                }
                for word in words_needing_upgrade
            ]
        )
        for word, card in zip(words_needing_upgrade, upgraded_cards, strict=True):
            db.update_word_example(
                word["id"],
                card["example"].strip(),
                card["example_translation"].strip(),
            )
        notes = db.list_wrong_notes(include_graduated=include_graduated)

    return notes


def _quiz_priority(word: dict[str, Any]) -> float:
    attempts = word["correct_count"] + word["wrong_count"]
    score = 1.0
    score += max(0.0, 120.0 - attempts * 25.0)
    score += word["wrong_count"] * 6.0
    score -= word["correct_count"] * 2.0
    score -= word["current_streak"] * 3.5

    if word["last_result"] == 0:
        score += 8.0
    elif word["last_result"] == 1:
        score -= 12.0
    else:
        score += 6.0

    if not word["last_quizzed_at"]:
        score += 5.0
    else:
        last_quizzed_at = datetime.fromisoformat(word["last_quizzed_at"])
        hours_since = max(
            (datetime.now(timezone.utc) - last_quizzed_at).total_seconds() / 3600,
            0.0,
        )
        score += min(hours_since / 24, 3.0)

    return round(score, 2)


def _attempts(word: dict[str, Any]) -> int:
    return word["correct_count"] + word["wrong_count"]


def _created_at(word: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(word["created_at"])


def _last_quizzed_at(word: dict[str, Any]) -> datetime | None:
    if not word["last_quizzed_at"]:
        return None
    return datetime.fromisoformat(word["last_quizzed_at"])


def _build_quiz_candidate(word: dict[str, Any]) -> dict[str, Any]:
    attempts = _attempts(word)
    return {
        "id": word["id"],
        "word": word["word"],
        "meaning": word["meaning"],
        "example": word["example"],
        "correct_count": word["correct_count"],
        "wrong_count": word["wrong_count"],
        "current_streak": word["current_streak"],
        "attempts": attempts,
        "priority_score": _quiz_priority(word),
        "created_at": word["created_at"],
        "last_result": word["last_result"],
        "last_quizzed_at": word["last_quizzed_at"],
    }


def _quiz_sort_key(candidate: dict[str, Any]) -> tuple[Any, ...]:
    last_quizzed_at = _last_quizzed_at(candidate)
    # 1) 아직 덜 풀어본 단어 우선
    # 2) 같은 풀이 횟수면 점수 높은 단어 우선
    # 3) 그래도 같으면 먼저 등록한 단어 우선
    # 4) 마지막으로는 오래 안 본 단어 우선
    return (
        candidate["attempts"],
        -candidate["priority_score"],
        _created_at(candidate),
        last_quizzed_at or datetime.min.replace(tzinfo=timezone.utc),
    )


def get_next_quiz_word() -> dict[str, Any] | None:
    words = db.list_words()
    if not words:
        return None

    candidates = [_build_quiz_candidate(word) for word in words]
    candidates.sort(key=_quiz_sort_key)

    now = datetime.now(timezone.utc)
    recent_correct_ids = {
        candidate["id"]
        for candidate in candidates
        if candidate["last_result"] == 1
        and candidate["last_quizzed_at"]
        and (
            now - datetime.fromisoformat(candidate["last_quizzed_at"])
        ).total_seconds()
        < RECENTLY_MASTERED_COOLDOWN_SECONDS
    }

    if len(candidates) > 1:
        filtered_candidates = [
            candidate for candidate in candidates if candidate["id"] not in recent_correct_ids
        ]
        if filtered_candidates:
            candidates = filtered_candidates

    chosen = candidates[0]
    return {
        "id": chosen["id"],
        "word": chosen["word"],
        "meaning": chosen["meaning"],
        "example": chosen["example"],
        "correct_count": chosen["correct_count"],
        "wrong_count": chosen["wrong_count"],
        "current_streak": chosen["current_streak"],
        "priority_score": chosen["priority_score"],
    }


def _normalize_meaning(text: str) -> str:
    return re.sub(r"\s+", "", text.strip().lower())


def grade_quiz_answer(word_id: int, user_answer: str) -> dict[str, Any]:
    word = db.get_word_by_id(word_id)
    if not word:
        raise ValueError("Word not found.")

    normalized_answer = _normalize_meaning(user_answer)
    normalized_meaning = _normalize_meaning(word["meaning"])

    if normalized_answer and (
        normalized_answer in normalized_meaning or normalized_meaning in normalized_answer
    ):
        result = {
            "is_correct": True,
            "feedback": "핵심 뜻을 잘 맞췄습니다.",
        }
    else:
        ai = OpenAIService()
        result = ai.evaluate_answer(
            word=word["word"],
            meaning=word["meaning"],
            user_answer=user_answer,
        )

    updated = db.record_quiz_attempt(
        word_id=word_id,
        user_answer=user_answer.strip(),
        is_correct=result["is_correct"],
        feedback=result["feedback"],
    )
    return {
        "is_correct": result["is_correct"],
        "feedback": result["feedback"],
        "canonical_meaning": word["meaning"],
        "updated_stats": updated,
    }
