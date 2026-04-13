from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DATA_DIR = Path(os.getenv("DATA_DIR", str(DEFAULT_DATA_DIR)))
DB_PATH = DATA_DIR / "voca.db"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_database() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL UNIQUE,
                meaning TEXT NOT NULL,
                example TEXT NOT NULL,
                example_translation TEXT NOT NULL DEFAULT '',
                concept_label TEXT NOT NULL DEFAULT '',
                domain_label TEXT NOT NULL DEFAULT '',
                is_graduated INTEGER NOT NULL DEFAULT 0,
                graduated_at TEXT,
                embedding TEXT,
                correct_count INTEGER NOT NULL DEFAULT 0,
                wrong_count INTEGER NOT NULL DEFAULT 0,
                current_streak INTEGER NOT NULL DEFAULT 0,
                last_result INTEGER,
                last_quizzed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(words)").fetchall()
        }
        if "example_translation" not in columns:
            conn.execute(
                """
                ALTER TABLE words
                ADD COLUMN example_translation TEXT NOT NULL DEFAULT ''
                """
            )
        if "concept_label" not in columns:
            conn.execute(
                """
                ALTER TABLE words
                ADD COLUMN concept_label TEXT NOT NULL DEFAULT ''
                """
            )
        if "domain_label" not in columns:
            conn.execute(
                """
                ALTER TABLE words
                ADD COLUMN domain_label TEXT NOT NULL DEFAULT ''
                """
            )
        if "is_graduated" not in columns:
            conn.execute(
                """
                ALTER TABLE words
                ADD COLUMN is_graduated INTEGER NOT NULL DEFAULT 0
                """
            )
        if "graduated_at" not in columns:
            conn.execute(
                """
                ALTER TABLE words
                ADD COLUMN graduated_at TEXT
                """
            )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_id INTEGER NOT NULL,
                user_answer TEXT NOT NULL,
                is_correct INTEGER NOT NULL,
                feedback TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(word_id) REFERENCES words(id)
            )
            """
        )
        conn.commit()


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    ensure_database()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def normalize_word(raw_word: str) -> str:
    return raw_word.strip().lower()


def get_existing_words(normalized_words: list[str]) -> dict[str, dict[str, Any]]:
    if not normalized_words:
        return {}

    placeholders = ",".join("?" for _ in normalized_words)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM words WHERE word IN ({placeholders})",
            normalized_words,
        ).fetchall()
    return {row["word"]: dict(row) for row in rows}


def insert_word(
    word: str,
    meaning: str,
    example: str,
    example_translation: str,
    concept_label: str,
    domain_label: str,
    embedding: list[float] | None,
) -> dict[str, Any]:
    now = utc_now_iso()
    embedding_json = json.dumps(embedding) if embedding else None
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO words (
                word, meaning, example, example_translation, concept_label, domain_label, embedding, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                word,
                meaning,
                example,
                example_translation,
                concept_label,
                domain_label,
                embedding_json,
                now,
                now,
            ),
        )
        word_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return dict(row)


def list_words(include_graduated: bool = False, only_graduated: bool = False) -> list[dict[str, Any]]:
    where_clause = ""
    params: tuple[Any, ...] = ()
    if only_graduated:
        where_clause = "WHERE is_graduated = 1"
    elif not include_graduated:
        where_clause = "WHERE is_graduated = 0"

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT *
            FROM words
            {where_clause}
            ORDER BY (correct_count + wrong_count) ASC, created_at ASC, word ASC
            """,
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def get_word_by_id(word_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return dict(row) if row else None


def delete_word(word_id: int) -> bool:
    with get_conn() as conn:
        conn.execute("DELETE FROM quiz_attempts WHERE word_id = ?", (word_id,))
        cursor = conn.execute("DELETE FROM words WHERE id = ?", (word_id,))
    return cursor.rowcount > 0


def update_graduation(word_id: int, is_graduated: bool) -> dict[str, Any] | None:
    graduated_at = utc_now_iso() if is_graduated else None
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE words
            SET is_graduated = ?,
                graduated_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (int(is_graduated), graduated_at, utc_now_iso(), word_id),
        )
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return dict(row) if row else None


def list_wrong_notes(include_graduated: bool = False) -> list[dict[str, Any]]:
    where_clause = "WHERE w.wrong_count > 0"
    if not include_graduated:
        where_clause += " AND w.is_graduated = 0"

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                w.*,
                (
                    SELECT qa.user_answer
                    FROM quiz_attempts qa
                    WHERE qa.word_id = w.id AND qa.is_correct = 0
                    ORDER BY qa.created_at DESC
                    LIMIT 1
                ) AS last_wrong_answer,
                (
                    SELECT qa.feedback
                    FROM quiz_attempts qa
                    WHERE qa.word_id = w.id AND qa.is_correct = 0
                    ORDER BY qa.created_at DESC
                    LIMIT 1
                ) AS last_wrong_feedback,
                (
                    SELECT qa.created_at
                    FROM quiz_attempts qa
                    WHERE qa.word_id = w.id AND qa.is_correct = 0
                    ORDER BY qa.created_at DESC
                    LIMIT 1
                ) AS last_wrong_at
            FROM words w
            {where_clause}
            ORDER BY w.wrong_count DESC, last_wrong_at DESC, w.created_at ASC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def update_example_translation(word_id: int, example_translation: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE words
            SET example_translation = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (example_translation, utc_now_iso(), word_id),
        )
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return dict(row) if row else None


def update_word_example(
    word_id: int,
    example: str,
    example_translation: str,
    concept_label: str,
    domain_label: str,
) -> dict[str, Any] | None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE words
            SET example = ?,
                example_translation = ?,
                concept_label = ?,
                domain_label = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                example,
                example_translation,
                concept_label,
                domain_label,
                utc_now_iso(),
                word_id,
            ),
        )
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return dict(row) if row else None


def record_quiz_attempt(word_id: int, user_answer: str, is_correct: bool, feedback: str) -> dict[str, Any] | None:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO quiz_attempts (word_id, user_answer, is_correct, feedback, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (word_id, user_answer, int(is_correct), feedback, now),
        )
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
        if row is None:
            return None

        correct_count = row["correct_count"] + (1 if is_correct else 0)
        wrong_count = row["wrong_count"] + (0 if is_correct else 1)
        current_streak = row["current_streak"] + 1 if is_correct else 0

        conn.execute(
            """
            UPDATE words
            SET correct_count = ?,
                wrong_count = ?,
                current_streak = ?,
                last_result = ?,
                last_quizzed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                correct_count,
                wrong_count,
                current_streak,
                int(is_correct),
                now,
                now,
                word_id,
            ),
        )
        updated = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return dict(updated) if updated else None
