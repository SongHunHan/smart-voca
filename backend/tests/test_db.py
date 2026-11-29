from __future__ import annotations

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from app import db


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temporary.name)
        self.database = self.data_dir / "voca.db"
        self.settings = patch.multiple(db, DATA_DIR=self.data_dir, DB_PATH=self.database)
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.addCleanup(self.temporary.cleanup)

    def legacy_database(self) -> dict:
        with sqlite3.connect(self.database) as conn:
            conn.executescript(
                """
                CREATE TABLE words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word TEXT NOT NULL UNIQUE, meaning TEXT NOT NULL,
                    example TEXT NOT NULL, example_translation TEXT NOT NULL DEFAULT '',
                    concept_label TEXT NOT NULL DEFAULT '', domain_label TEXT NOT NULL DEFAULT '',
                    is_graduated INTEGER NOT NULL DEFAULT 0, graduated_at TEXT, embedding TEXT,
                    correct_count INTEGER NOT NULL DEFAULT 0, wrong_count INTEGER NOT NULL DEFAULT 0,
                    current_streak INTEGER NOT NULL DEFAULT 0, last_result INTEGER,
                    last_quizzed_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE quiz_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, word_id INTEGER NOT NULL,
                    user_answer TEXT NOT NULL, is_correct INTEGER NOT NULL,
                    feedback TEXT NOT NULL, created_at TEXT NOT NULL,
                    FOREIGN KEY(word_id) REFERENCES words(id)
                );
                INSERT INTO words VALUES (
                    83, 'apple', '사과', 'I ate an apple.', '나는 사과를 먹었다.',
                    'fruit', 'daily life', 1, '2026-11-25T00:00:00+00:00', '[0.1, 0.2]',
                    3, 1, 2, 1, '2026-11-25T00:00:00+00:00',
                    '2026-11-20T00:00:00+00:00', '2026-11-25T00:00:00+00:00'
                );
                INSERT INTO quiz_attempts VALUES (
                    17, 83, '배', 0, '사과입니다.', '2026-11-24T00:00:00+00:00'
                );
                """
            )
            conn.row_factory = sqlite3.Row
            return dict(conn.execute("SELECT * FROM words").fetchone())

    def test_migration_preserves_learning_records_and_creates_original_backup(self) -> None:
        before = self.legacy_database()
        db.ensure_database()
        removed_columns = {"embedding", "concept_label", "domain_label"}
        self.assertEqual(
            db.get_word_by_id(83),
            {key: value for key, value in before.items() if key not in removed_columns},
        )
        self.assertEqual(db.list_wrong_notes(include_graduated=True)[0]["last_wrong_answer"], "배")
        with sqlite3.connect(self.database) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM quiz_attempts").fetchone()[0], 1)
        backup = self.data_dir / "backups" / "voca-before-sentence-upgrade.db"
        original_backup = backup.read_bytes()
        with sqlite3.connect(backup) as conn:
            self.assertEqual(conn.execute("SELECT embedding FROM words WHERE id = 83").fetchone()[0], "[0.1, 0.2]")
            self.assertEqual(conn.execute("SELECT word_id FROM quiz_attempts WHERE id = 17").fetchone()[0], 83)
        db.ensure_database()
        self.assertEqual(backup.read_bytes(), original_backup)
        new_word = db.insert_word("banana", "바나나", "I ate a banana.", "바나나를 먹었다.")
        self.assertGreater(new_word["id"], 83)
        updated = db.update_word_example(83, "An updated example.", "수정한 예문.")
        self.assertEqual(updated["example_translation"], "수정한 예문.")
        self.assertEqual(updated["correct_count"], 3)

    def test_migration_rolls_back_all_drops_when_one_column_cannot_be_removed(self) -> None:
        before = self.legacy_database()
        with sqlite3.connect(self.database) as conn:
            conn.execute("CREATE VIEW legacy_view AS SELECT embedding FROM words")
        with self.assertRaises(sqlite3.OperationalError):
            db.ensure_database()
        with sqlite3.connect(self.database) as conn:
            conn.row_factory = sqlite3.Row
            self.assertEqual(dict(conn.execute("SELECT * FROM words").fetchone()), before)
        self.assertTrue((self.data_dir / "backups" / "voca-before-sentence-upgrade.db").is_file())

    def test_backup_failure_prevents_migration(self) -> None:
        before = self.legacy_database()
        with patch.object(db, "_backup_before_sentence_upgrade", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                db.ensure_database()
        with sqlite3.connect(self.database) as conn:
            conn.row_factory = sqlite3.Row
            self.assertEqual(dict(conn.execute("SELECT * FROM words").fetchone()), before)

    def test_sentence_crud_and_normalized_duplicates(self) -> None:
        sentence = "Could you  help me?"
        first = db.insert_sentence(sentence, "도와주시겠어요?", "여행 영어")
        self.assertEqual(first["sentence"], sentence)
        self.assertFalse((self.data_dir / "backups").exists())
        found = db.get_existing_sentences([" COULD YOU\nHELP ME? "])
        self.assertEqual(found["could you help me?"]["id"], first["id"])
        self.assertEqual(db.get_existing_sentences([]), {})
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_sentence("could you help me?", "중복", "일상 영어")
        self.assertEqual(len(db.list_sentences()), 1)
        graduated = db.update_sentence_graduation(first["id"], True)
        self.assertTrue(graduated["is_graduated"])
        self.assertIsNotNone(graduated["graduated_at"])
        self.assertEqual(db.list_sentences(), [])
        self.assertEqual(len(db.list_sentences(only_graduated=True)), 1)
        self.assertEqual(len(db.list_sentences(include_graduated=True)), 1)
        restored = db.update_sentence_graduation(first["id"], False)
        self.assertIsNone(restored["graduated_at"])
        self.assertEqual(db.get_sentence_by_id(first["id"]), restored)
        self.assertTrue(db.delete_sentence(first["id"]))
        self.assertFalse(db.delete_sentence(first["id"]))
        self.assertIsNone(db.get_sentence_by_id(first["id"]))
        self.assertIsNone(db.update_sentence_graduation(first["id"], True))

    def test_daily_story_first_writer_wins_and_dates_are_independent(self) -> None:
        self.assertIsNone(db.get_daily_story("2026-11-25"))
        payload = {"title": "첫 스토리", "turns": [{"sentence_id": 1, "english": "Hello."}]}
        first = db.save_daily_story("2026-11-25", payload)
        self.assertEqual(first["story_date"], "2026-11-25")
        self.assertIn("created_at", first)
        self.assertEqual(db.save_daily_story("2026-11-25", {"title": "다른 스토리"}), first)
        second = db.save_daily_story("2026-11-26", {"title": "다음 날"})
        self.assertEqual(second["title"], "다음 날")
        self.assertEqual(db.get_daily_story("2026-11-25"), first)

    def test_concurrent_story_writes_return_same_cached_story(self) -> None:
        db.ensure_database()
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(
                lambda title: db.save_daily_story("2026-11-25", {"title": title}),
                ["First", "Second"],
            ))
        self.assertEqual(outcomes[0], outcomes[1])
        with sqlite3.connect(self.database) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM daily_stories").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
