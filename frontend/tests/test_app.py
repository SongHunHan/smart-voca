from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests
from streamlit.testing.v1 import AppTest


APP_FILE = Path(__file__).resolve().parents[1] / "app.py"
MENUS = ["단어 암기장", "단어 퀴즈", "문장 암기장", "스토리 퀴즈", "단어 입력", "문장 입력", "오답노트"]


def response(payload, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload, ensure_ascii=False).encode()
    return result


class AppTests(unittest.TestCase):
    def setUp(self):
        self.sentences = [{
            "id": 1, "sentence": "Could you help me?", "meaning": "도와주시겠어요?",
            "category": "일상 영어", "is_graduated": False, "graduated_at": None,
            "created_at": "2026-11-25T00:00:00+00:00", "updated_at": "2026-11-25T00:00:00+00:00",
        }]
        self.story = {
            "story_date": "2026-11-25", "title": "처음 방문한 호텔", "context": "여행자가 직원에게 도움을 요청합니다.",
            "created_at": "2026-11-24T15:00:00+00:00",
            "turns": [
                {"speaker": "Staff", "text": "Welcome to our hotel.", "translation": "호텔에 오신 것을 환영합니다.", "sentence_id": None},
                {"speaker": "Guest", "text": "Could you help me?", "translation": "도와주시겠어요?", "sentence_id": 1},
                {"speaker": "Staff", "text": "Of course, take your time.", "translation": "물론이죠. 천천히 하세요.", "sentence_id": 2},
            ],
        }
        self.story_status = 200
        self.get = patch("requests.get", side_effect=self.get_response).start()
        self.post = patch("requests.post").start()
        self.update = patch("requests.patch", side_effect=self.update_sentence).start()
        self.delete = patch("requests.delete", side_effect=self.delete_sentence).start()
        self.addCleanup(patch.stopall)
        self.app = AppTest.from_file(str(APP_FILE), default_timeout=10).run()
        self.assert_ok()

    def get_response(self, url, **kwargs):
        parsed = urlsplit(url)
        if parsed.path == "/api/stories/today":
            return response(self.story, self.story_status)
        if parsed.path == "/api/sentences":
            graduated = parse_qs(parsed.query).get("only_graduated") == ["true"]
            return response([item for item in self.sentences if item["is_graduated"] == graduated])
        if parsed.path == "/api/quiz/next":
            return response({"id": 1, "word": "apple", "correct_count": 0, "wrong_count": 0, "priority_score": 1})
        return response([])

    def update_sentence(self, url, **kwargs):
        self.sentences[0]["is_graduated"] = kwargs["json"]["is_graduated"]
        return response(self.sentences[0])

    def delete_sentence(self, url, **kwargs):
        self.sentences.clear()
        return response({"deleted": True})

    def assert_ok(self):
        self.assertFalse(self.app.exception, [item.message for item in self.app.exception])

    def open_menu(self, label):
        self.app.sidebar.radio[0].set_value(label).run()
        self.assert_ok()

    def click(self, label):
        next(button for button in self.app.button if button.label == label).click().run()
        self.assert_ok()

    def test_menu_has_exact_order_without_graph(self):
        self.assertEqual(self.app.sidebar.radio[0].options, MENUS)
        self.assertEqual(self.app.subheader[0].value, "단어 암기장")

    def test_sentence_input_preserves_manual_meaning_and_allows_automatic_translation(self):
        self.open_menu("문장 입력")
        self.post.return_value = response({"sentence": self.sentences[0], "created": True})
        self.app.text_area[0].input("Could you help me?")
        self.app.text_area[1].input("도와주시겠어요?")
        self.app.selectbox[0].set_value("여행 영어")
        self.click("문장 저장")
        self.assertEqual(self.post.call_args.kwargs["json"], {
            "sentence": "Could you help me?", "meaning": "도와주시겠어요?", "category": "여행 영어",
        })
        self.assertEqual(self.post.call_args.kwargs["timeout"], 120)
        self.assertTrue(self.app.success)
        self.app.text_area[1].input("")
        self.post.return_value = response({"sentence": self.sentences[0], "created": False})
        self.click("문장 저장")
        self.assertEqual(self.post.call_args.kwargs["json"]["meaning"], "")
        self.assertIn("이미 저장된 문장", self.app.info[0].value)

    def test_sentence_input_handles_empty_api_error_and_connection_failure(self):
        self.open_menu("문장 입력")
        self.click("문장 저장")
        self.post.assert_not_called()
        self.assertEqual(self.app.warning[0].value, "영어 문장을 입력해주세요.")
        self.app.text_area[0].input("Could you help me?")
        self.post.return_value = response({"detail": "번역을 준비하지 못했습니다."}, 503)
        self.click("문장 저장")
        self.assertEqual(self.app.error[0].value, "번역을 준비하지 못했습니다.")
        self.assertEqual(self.app.text_area[0].value, "Could you help me?")
        self.post.side_effect = requests.Timeout()
        self.click("문장 저장")
        self.assertIn("다시 시도", self.app.error[0].value)
        self.assertEqual(self.app.text_area[0].value, "Could you help me?")

    def test_sentence_notebook_listen_graduation_restore_and_delete(self):
        self.open_menu("문장 암기장")
        self.assertEqual(self.app.text[0].value, "도와주시겠어요?")
        english = self.app.expander[0]
        self.assertEqual(english.label, "영어 보기")
        self.assertFalse(english.proto.expanded)
        self.assertEqual(english.text[0].value, "Could you help me?")
        self.app.checkbox(key="sentence_expand_english").set_value(True).run()
        self.assert_ok()
        self.assertTrue(self.app.expander[0].proto.expanded)
        self.assertEqual(self.app.text[0].value, "도와주시겠어요?")
        self.assertIn('data-word="Could you help me?"', self.app.get("iframe")[0].proto.srcdoc)
        self.click("졸업")
        self.app.run()
        self.assert_ok()
        self.assertTrue(self.update.call_args.kwargs["json"]["is_graduated"])
        self.assertIn("먼저 저장", self.app.info[0].value)
        self.app.radio(key="sentence_view_mode").set_value("졸업 문장").run()
        self.assert_ok()
        self.assertEqual(self.app.text[0].value, "도와주시겠어요?")
        self.assertEqual(self.app.expander[0].text[0].value, "Could you help me?")
        self.assertEqual(len(self.app.get("iframe")), 1)
        self.click("복귀")
        self.app.run()
        self.assertFalse(self.update.call_args.kwargs["json"]["is_graduated"])
        self.app.radio(key="sentence_view_mode").set_value("학습 중 문장").run()
        self.click("삭제")
        self.app.run()
        self.assert_ok()
        self.assertEqual(len(self.app.get("iframe")), 0)
        self.assertTrue(self.delete.call_args.args[0].endswith("/api/sentences/1"))

    def test_story_hides_original_and_listen_until_revealed_and_resets_on_new_day(self):
        self.open_menu("스토리 퀴즈")
        self.assertEqual(self.get.call_args.kwargs["timeout"], 120)
        self.assertIn("Welcome to our hotel.", [item.value for item in self.app.text])
        self.assertNotIn("Could you help me?", [item.value for item in self.app.text])
        self.assertEqual(len(self.app.get("iframe")), 0)
        self.app.toggle[0].set_value(True).run()
        self.assert_ok()
        self.assertIn("Could you help me?", [item.value for item in self.app.text])
        self.assertEqual(len(self.app.get("iframe")), 1)
        self.app.toggle[0].set_value(False).run()
        self.assertNotIn("Could you help me?", [item.value for item in self.app.text])
        self.app.toggle[0].set_value(True).run()
        self.story["story_date"] = "2026-11-26"
        self.app.run()
        self.assert_ok()
        self.assertFalse(self.app.toggle[0].value)
        self.assertNotIn("Could you help me?", [item.value for item in self.app.text])
        self.assertEqual(len(self.app.get("iframe")), 0)

    def test_story_explains_insufficient_sentences_and_generation_errors(self):
        self.story = None
        self.open_menu("스토리 퀴즈")
        self.assertIn("2개 이상", self.app.info[0].value)
        self.story = {"detail": "스토리 생성에 실패했습니다. 잠시 후 다시 시도해주세요."}
        self.story_status = 503
        self.app.run()
        self.assert_ok()
        self.assertEqual(self.app.error[0].value, self.story["detail"])

    def test_word_quiz_still_clears_answer_when_same_word_reappears(self):
        self.open_menu("단어 퀴즈")
        self.post.return_value = response({"is_correct": True, "feedback": "정답입니다.", "canonical_meaning": "사과"})
        self.app.text_input[0].input("사과")
        self.click("정답 확인")
        self.assertEqual(self.app.text_input[0].value, "사과")
        self.click("다음 문제")
        self.assertEqual(self.app.text_input[0].value, "")
        self.assertIsNone(self.app.session_state.quiz_result)


if __name__ == "__main__":
    unittest.main()
