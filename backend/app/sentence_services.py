from __future__ import annotations

import random
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db
from .openai_client import OpenAIService

KST = timezone(timedelta(hours=9))
SENTENCE_CATEGORIES = ("일상 영어", "비즈니스 영어", "여행 영어", "기타")
MAX_SENTENCE_LENGTH = 1000
MAX_MEANING_LENGTH = 2000
MAX_STORY_SENTENCES = 5
_story_generation_lock = threading.Lock()


def import_sentence(
    sentence: str, meaning: str = "", category: str = "일상 영어"
) -> dict[str, Any]:
    if not isinstance(sentence, str):
        raise ValueError("영어 문장을 입력해주세요.")
    sentence = " ".join(sentence.split())
    if not sentence or not re.search(r"[A-Za-z]", sentence):
        raise ValueError("영어 문장을 입력해주세요.")
    if len(sentence) > MAX_SENTENCE_LENGTH:
        raise ValueError(f"영어 문장은 {MAX_SENTENCE_LENGTH}자 이내로 입력해주세요.")
    if not isinstance(meaning, str) or len(meaning) > MAX_MEANING_LENGTH:
        raise ValueError(f"한국어 뜻은 {MAX_MEANING_LENGTH}자 이내로 입력해주세요.")
    if category not in SENTENCE_CATEGORIES:
        raise ValueError("올바른 문장 분류를 선택해주세요.")

    normalized = db.normalize_sentence(sentence)
    existing = db.get_existing_sentences([sentence]).get(normalized)
    if existing:
        return {"sentence": existing, "created": False}

    meaning = meaning.strip() or OpenAIService().translate_sentence(sentence)
    if not isinstance(meaning, str) or not meaning.strip() or len(meaning) > MAX_MEANING_LENGTH:
        raise ValueError("문장의 한국어 뜻을 생성하지 못했습니다. 직접 입력하거나 다시 시도해주세요.")
    try:
        saved = db.insert_sentence(sentence, meaning.strip(), category)
    except sqlite3.IntegrityError:
        # Concurrent duplicate imports should return the already-saved card.
        existing = db.get_existing_sentences([sentence]).get(normalized)
        if not existing:
            raise
        return {"sentence": existing, "created": False}
    return {"sentence": saved, "created": True}


def _required_text(value: Any, label: str, max_length: int = 2000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ValueError(f"스토리의 {label} 형식이 올바르지 않습니다.")
    return value.strip()


def _validate_story(payload: Any, sentences: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("스토리 형식이 올바르지 않습니다.")
    title = _required_text(payload.get("title"), "제목", 200)
    context = _required_text(payload.get("context"), "상황")
    turns = payload.get("turns")
    if not isinstance(turns, list) or not 2 <= len(turns) <= 30:
        raise ValueError("스토리 대화는 2~30개 문장이어야 합니다.")

    targets = {item["id"]: item for item in sentences}
    used_ids: set[int] = set()
    speakers: set[str] = set()
    visible_texts = [title, context]
    validated_turns = []
    for turn in turns:
        if not isinstance(turn, dict):
            raise ValueError("스토리 대화 형식이 올바르지 않습니다.")
        speaker = _required_text(turn.get("speaker"), "화자", 80)
        text = _required_text(turn.get("text"), "영어 문장")
        translation = _required_text(turn.get("translation"), "한국어 해석")
        if "sentence_id" not in turn:
            raise ValueError("스토리 문장 정보가 누락되었습니다.")
        sentence_id = turn["sentence_id"]
        if sentence_id is not None:
            if type(sentence_id) is not int or sentence_id not in targets or sentence_id in used_ids:
                raise ValueError("스토리에 잘못되거나 중복된 학습 문장이 있습니다.")
            target = targets[sentence_id]
            if text != target["sentence"]:
                raise ValueError("저장된 영어 문장이 스토리에서 변경되었습니다.")
            used_ids.add(sentence_id)
            translation = target["meaning"]
        else:
            visible_texts.append(text)
        visible_texts.extend((speaker, translation))
        speakers.add(speaker.casefold())
        validated_turns.append(
            {"speaker": speaker, "text": text, "translation": translation, "sentence_id": sentence_id}
        )

    # Candidates may span unrelated situations. Keep only the sentences that
    # fit the dialogue, rather than forcing every candidate into one story.
    if not 2 <= len(used_ids) <= MAX_STORY_SENTENCES:
        raise ValueError(f"스토리에는 학습 문장이 2~{MAX_STORY_SENTENCES}개 필요합니다.")
    if len(speakers) < 2:
        raise ValueError("스토리에는 두 명 이상의 화자가 필요합니다.")
    for target in sentences:
        normalized_target = db.normalize_sentence(target["sentence"])
        if any(normalized_target in db.normalize_sentence(text) for text in visible_texts):
            raise ValueError("가려야 할 학습 문장이 스토리의 다른 부분에 노출되었습니다.")
    return {"title": title, "context": context, "turns": validated_turns}


def get_daily_story(now: datetime | None = None) -> dict[str, Any] | None:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        raise ValueError("스토리 생성 시각에는 시간대 정보가 필요합니다.")
    story_date = current_time.astimezone(KST).date().isoformat()
    cached = db.get_daily_story(story_date)
    if cached:
        return cached

    # Background generation and an opening browser can request the same day together.
    with _story_generation_lock:
        if now is None:
            # A request queued behind another generation may cross KST midnight.
            story_date = datetime.now(timezone.utc).astimezone(KST).date().isoformat()
        cached = db.get_daily_story(story_date)
        if cached:
            return cached
        candidates = sorted(db.list_sentences(), key=lambda item: item["id"])
        if len(candidates) < 2:
            return None
        selected = random.Random(story_date).sample(candidates, min(MAX_STORY_SENTENCES, len(candidates)))
        ai = OpenAIService()
        for attempt in range(2):
            try:
                payload = _validate_story(ai.generate_story(selected, story_date), selected)
                break
            except ValueError:
                if attempt:
                    raise
        return db.save_daily_story(story_date, payload)
