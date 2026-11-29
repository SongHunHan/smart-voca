from __future__ import annotations

import copy
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from app import db, sentence_services


def valid_story(sentences, story_date):
    return {
        "title": "함께 떠나는 여행",
        "context": "두 사람이 여행 계획을 이야기합니다.",
        "turns": [
            {
                "speaker": "Mina" if index % 2 == 0 else "Alex",
                "text": sentence["sentence"],
                "translation": "모델이 생성한 해석",
                "sentence_id": sentence["id"],
            }
            for index, sentence in enumerate(sentences)
        ],
    }


class SentenceServicesTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        for name, value in (("DATA_DIR", root), ("DB_PATH", root / "voca.db")):
            patcher = patch.object(db, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        db.ensure_database()
        self.now = datetime(2026, 11, 25, 10, tzinfo=timezone.utc)

    def add_sentences(self, count=2):
        examples = [
            ("Could you help me?", "저를 도와주시겠어요?"),
            ("Where is the station?", "역이 어디에 있나요?"),
        ]
        examples.extend((f"This is example number {index}.", f"이것은 {index}번 예문입니다.") for index in range(3, count + 1))
        return [db.insert_sentence(text, meaning, "일상 영어") for text, meaning in examples[:count]]

    def test_manual_meaning_preserves_sentence_and_skips_ai(self):
        with patch.object(sentence_services, "OpenAIService") as ai:
            result = sentence_services.import_sentence("  Could  you help me?  ", " 도와주시겠어요? ", "여행 영어")
        self.assertTrue(result["created"])
        self.assertEqual(result["sentence"]["sentence"], "Could you help me?")
        self.assertEqual(result["sentence"]["meaning"], "도와주시겠어요?")
        self.assertEqual(result["sentence"]["category"], "여행 영어")
        ai.assert_not_called()

    def test_duplicate_ignores_case_and_whitespace_without_translation(self):
        original = self.add_sentences()[0]
        with patch.object(sentence_services, "OpenAIService") as ai:
            result = sentence_services.import_sentence("COULD   YOU help ME?")
        self.assertFalse(result["created"])
        self.assertEqual(result["sentence"]["id"], original["id"])
        ai.assert_not_called()

    def test_blank_meaning_translates_and_empty_translation_is_not_saved(self):
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.translate_sentence.return_value = "안녕하세요."
            result = sentence_services.import_sentence("Hello there.", "  ")
            self.assertEqual(result["sentence"]["meaning"], "안녕하세요.")
            ai.return_value.translate_sentence.assert_called_once_with("Hello there.")
            ai.return_value.translate_sentence.return_value = " "
            with self.assertRaises(ValueError):
                sentence_services.import_sentence("Another sentence.")
        self.assertEqual(len(db.list_sentences()), 1)

    def test_invalid_input_is_rejected_before_ai(self):
        cases = [
            {"sentence": "   "},
            {"sentence": "한글만 입력"},
            {"sentence": "a" * 1001},
            {"sentence": "Hello.", "meaning": "뜻" * 2001},
            {"sentence": "Hello.", "category": "unknown"},
        ]
        with patch.object(sentence_services, "OpenAIService") as ai:
            for kwargs in cases:
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    sentence_services.import_sentence(**kwargs)
            ai.assert_not_called()
        self.assertEqual(db.list_sentences(), [])

    def test_fewer_than_two_active_sentences_does_not_generate(self):
        with patch.object(sentence_services, "OpenAIService") as ai:
            self.assertIsNone(sentence_services.get_daily_story(self.now))
            self.add_sentences(1)
            self.assertIsNone(sentence_services.get_daily_story(self.now))
            ai.assert_not_called()

    def test_story_persists_per_kst_day_and_keeps_saved_meanings(self):
        saved = self.add_sentences()
        before_midnight = datetime(2026, 11, 25, 14, 59, tzinfo=timezone.utc)
        after_midnight = datetime(2026, 11, 25, 15, 0, tzinfo=timezone.utc)
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.generate_story.side_effect = valid_story
            first = sentence_services.get_daily_story(before_midnight)
            cached = sentence_services.get_daily_story(before_midnight)
            next_day = sentence_services.get_daily_story(after_midnight)
            self.assertEqual(ai.return_value.generate_story.call_count, 2)
        self.assertEqual(first, cached)
        self.assertEqual(first["story_date"], "2026-11-25")
        self.assertEqual(next_day["story_date"], "2026-11-26")
        meanings = {item["id"]: item["meaning"] for item in saved}
        self.assertTrue(first["created_at"])
        for turn in first["turns"]:
            self.assertEqual(turn["translation"], meanings[turn["sentence_id"]])

    def test_only_active_sentences_and_at_most_five_are_selected(self):
        saved = self.add_sentences(8)
        db.update_sentence_graduation(saved[0]["id"], True)
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.generate_story.side_effect = valid_story
            result = sentence_services.get_daily_story(self.now)
            selected = ai.return_value.generate_story.call_args.args[0]
        self.assertEqual(len(selected), 5)
        self.assertNotIn(saved[0]["id"], [item["id"] for item in selected])
        self.assertEqual(len(result["turns"]), 5)

    def test_story_can_use_a_coherent_subset_of_candidates_and_is_cached(self):
        self.add_sentences(5)
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.generate_story.side_effect = lambda candidates, date: valid_story(candidates[:2], date)
            first = sentence_services.get_daily_story(self.now)
            cached = sentence_services.get_daily_story(self.now)
            candidates = ai.return_value.generate_story.call_args.args[0]
            ai.return_value.generate_story.assert_called_once()
        self.assertEqual(len(candidates), 5)
        self.assertEqual([turn["sentence_id"] for turn in first["turns"]], [item["id"] for item in candidates[:2]])
        self.assertEqual([turn["translation"] for turn in first["turns"]], [item["meaning"] for item in candidates[:2]])
        self.assertEqual(first, cached)

    def test_story_requires_two_to_five_targets_even_with_connecting_turns(self):
        candidates = self.add_sentences(6)
        for count in (0, 1, 6):
            with self.subTest(count=count):
                story = valid_story(candidates[:count], "2026-11-25")
                story["turns"].extend([
                    {"speaker": "Mina", "text": "Good morning.", "translation": "좋은 아침이에요.", "sentence_id": None},
                    {"speaker": "Alex", "text": "Welcome back.", "translation": "다시 오셨군요.", "sentence_id": None},
                ])
                with self.assertRaisesRegex(ValueError, "학습 문장이 2~5개"):
                    sentence_services._validate_story(story, candidates)

    def test_omitted_candidate_cannot_be_used_as_an_unmasked_connecting_turn(self):
        candidates = self.add_sentences(3)
        story = valid_story(candidates[:2], "2026-11-25")
        story["turns"].append({
            "speaker": "Alex", "text": candidates[2]["sentence"],
            "translation": candidates[2]["meaning"], "sentence_id": None,
        })
        with self.assertRaisesRegex(ValueError, "노출"):
            sentence_services._validate_story(story, candidates)

    def test_invalid_generated_story_retries_once_and_never_saves(self):
        saved = self.add_sentences()
        base = valid_story(saved, "2026-11-25")
        variants = []
        missing = copy.deepcopy(base)
        missing["turns"].pop()
        variants.append(missing)
        changed = copy.deepcopy(base)
        changed["turns"][0]["text"] = "A rewritten target sentence."
        variants.append(changed)
        repeated = copy.deepcopy(base)
        repeated["turns"].append(copy.deepcopy(repeated["turns"][0]))
        variants.append(repeated)
        unknown = copy.deepcopy(base)
        unknown["turns"][0]["sentence_id"] = 99999
        variants.append(unknown)
        boolean_id = copy.deepcopy(base)
        boolean_id["turns"][0]["sentence_id"] = True
        variants.append(boolean_id)
        leaked = copy.deepcopy(base)
        leaked["context"] += " " + saved[0]["sentence"]
        variants.append(leaked)
        ordinary_leak = copy.deepcopy(base)
        ordinary_leak["turns"].append({"speaker": "Alex", "text": saved[0]["sentence"], "translation": "해석", "sentence_id": None})
        variants.append(ordinary_leak)
        one_speaker = copy.deepcopy(base)
        for turn in one_speaker["turns"]:
            turn["speaker"] = "Mina"
        variants.append(one_speaker)

        for variant in variants:
            with self.subTest(variant=variant), patch.object(sentence_services, "OpenAIService") as ai:
                ai.return_value.generate_story.return_value = variant
                with self.assertRaises(ValueError):
                    sentence_services.get_daily_story(self.now)
                self.assertEqual(ai.return_value.generate_story.call_count, 2)
                self.assertIsNone(db.get_daily_story("2026-11-25"))

    def test_second_valid_generation_is_saved_after_invalid_first_attempt(self):
        self.add_sentences()
        with patch.object(sentence_services, "OpenAIService") as ai:
            calls = []
            def generate(sentences, date):
                calls.append(date)
                return {} if len(calls) == 1 else valid_story(sentences, date)
            ai.return_value.generate_story.side_effect = generate
            result = sentence_services.get_daily_story(self.now)
        self.assertEqual(result["story_date"], "2026-11-25")
        self.assertEqual(len(calls), 2)

    def test_api_failure_leaves_no_cached_story(self):
        self.add_sentences()
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.generate_story.side_effect = RuntimeError("Temporary API failure")
            with self.assertRaises(RuntimeError):
                sentence_services.get_daily_story(self.now)
        self.assertIsNone(db.get_daily_story("2026-11-25"))

    def test_concurrent_requests_generate_only_once(self):
        self.add_sentences()
        barrier = threading.Barrier(2)
        def request():
            barrier.wait(timeout=5)
            return sentence_services.get_daily_story(self.now)
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.generate_story.side_effect = valid_story
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(lambda _: request(), range(2)))
            ai.return_value.generate_story.assert_called_once()
        self.assertEqual(results[0], results[1])


if __name__ == "__main__":
    unittest.main()
