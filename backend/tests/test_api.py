from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app import db, main, sentence_services, services


class APITests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        for target, value in (("DATA_DIR", root), ("DB_PATH", root / "voca.db")):
            patcher = patch.object(db, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        scheduler = patch.object(main, "daily_story_loop", AsyncMock())
        scheduler.start()
        self.addCleanup(scheduler.stop)
        self.client_context = TestClient(main.app)
        self.client = self.client_context.__enter__()
        self.addCleanup(self.client_context.__exit__, None, None, None)

    def save_sentence(self, sentence="Could you help me?", meaning="도와주시겠어요?"):
        response = self.client.post("/api/sentences/import", json={
            "sentence": sentence, "meaning": meaning, "category": "여행 영어",
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_graph_route_removed_and_word_import_quiz_still_work(self):
        self.assertEqual(self.client.get("/api/graph").status_code, 404)
        with patch.object(services, "OpenAIService") as ai:
            ai.return_value.generate_word_cards.return_value = [{
                "word": "hello", "meaning": "안녕", "example": "Hello, it is nice to see you at our team meeting today.",
                "example_translation": "안녕하세요, 오늘 팀 회의에서 뵙게 되어 반갑습니다.",
            }]
            result = self.client.post("/api/words/import", json={"raw_text": "hello"})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual([call[0] for call in ai.return_value.method_calls], ["generate_word_cards"])
        saved = result.json()["added"][0]
        self.assertFalse({"embedding", "concept_label", "domain_label"} & saved.keys())
        question = self.client.get("/api/quiz/next").json()
        self.assertEqual(question["id"], saved["id"])
        answer = self.client.post("/api/quiz/answer", json={"word_id": saved["id"], "user_answer": "안녕"})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertTrue(answer.json()["is_correct"])
        self.assertEqual(answer.json()["updated_stats"]["correct_count"], 1)

    def test_sentence_duplicate_graduation_restore_and_delete(self):
        first = self.save_sentence()
        self.assertTrue(first["created"])
        duplicate = self.save_sentence("  COULD  YOU help me? ")
        self.assertFalse(duplicate["created"])
        sentence_id = first["sentence"]["id"]
        self.assertEqual(duplicate["sentence"]["id"], sentence_id)
        path = f"/api/sentences/{sentence_id}"
        graduated = self.client.patch(path + "/graduation", json={"is_graduated": True})
        self.assertEqual(graduated.status_code, 200)
        self.assertTrue(graduated.json()["is_graduated"])
        self.assertEqual(self.client.get("/api/sentences").json(), [])
        self.assertEqual(len(self.client.get("/api/sentences?only_graduated=true").json()), 1)
        self.client.patch(path + "/graduation", json={"is_graduated": False})
        self.assertEqual(len(self.client.get("/api/sentences").json()), 1)
        self.assertEqual(self.client.delete(path).json(), {"deleted": True})
        self.assertEqual(self.client.delete(path).status_code, 404)
        self.assertEqual(self.client.patch(path + "/graduation", json={"is_graduated": True}).status_code, 404)

    def test_auto_translation_and_invalid_input(self):
        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.translate_sentence.return_value = "내일 뵙겠습니다."
            response = self.client.post("/api/sentences/import", json={"sentence": "See you tomorrow."})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["sentence"]["meaning"], "내일 뵙겠습니다.")
            ai.return_value.translate_sentence.assert_called_once_with("See you tomorrow.")
        self.assertEqual(self.client.post("/api/sentences/import", json={"sentence": "   "}).status_code, 400)
        self.assertEqual(self.client.post("/api/sentences/import", json={"sentence": "Hi!", "category": "unknown"}).status_code, 422)
        self.assertEqual(self.client.post("/api/sentences/import", json={"sentence": "a" * 1001}).status_code, 422)

    def test_daily_story_uses_saved_sentences_and_is_cached(self):
        self.assertIsNone(self.client.get("/api/stories/today").json())
        self.save_sentence()
        self.save_sentence("Where is the station?", "역은 어디에 있나요?")

        def make_story(sentences, story_date):
            return {"title": "길 찾기", "context": "여행자가 길을 묻는 상황입니다.", "turns": [
                {"speaker": "Alex" if index % 2 == 0 else "Sam", "text": item["sentence"],
                 "translation": item["meaning"], "sentence_id": item["id"]}
                for index, item in enumerate(sentences)
            ]}

        with patch.object(sentence_services, "OpenAIService") as ai:
            ai.return_value.generate_story.side_effect = make_story
            first = self.client.get("/api/stories/today")
            self.assertEqual(first.status_code, 200, first.text)
            second = self.client.get("/api/stories/today")
            self.assertEqual(first.json(), second.json())
            ai.return_value.generate_story.assert_called_once()
        self.assertEqual(first.json()["story_date"], datetime.now(timezone(timedelta(hours=9))).date().isoformat())
        self.assertEqual({turn["text"] for turn in first.json()["turns"]}, {"Could you help me?", "Where is the station?"})

    def test_story_error_is_retryable_and_does_not_expose_upstream_details(self):
        with patch.object(sentence_services, "get_daily_story", side_effect=RuntimeError("upstream-private-detail")), self.assertLogs("app.main", level="ERROR"):
            result = self.client.get("/api/stories/today")
        self.assertEqual(result.status_code, 502)
        self.assertNotIn("upstream-private-detail", result.text)
        self.assertIn("다시 시도", result.json()["detail"])


if __name__ == "__main__":
    unittest.main()
