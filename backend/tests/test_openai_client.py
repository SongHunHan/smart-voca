from __future__ import annotations

import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.openai_client import OpenAIService


class ModelConfigurationTests(unittest.TestCase):
    def test_default_models_use_luna(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=True), patch("app.openai_client.OpenAI"):
            service = OpenAIService()
        self.assertEqual((service.word_model, service.quiz_model, service.story_model), ("gpt-6-luna",) * 3)

    def test_all_luna_calls_omit_unsupported_temperature(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=True), patch("app.openai_client.OpenAI") as client:
            service = OpenAIService()
            client.return_value.with_options.return_value = client.return_value
            create = client.return_value.chat.completions.create
            card = {"word": "hello", "meaning": "안녕", "example": "Hello there.", "example_translation": "안녕하세요."}
            cases = [
                (lambda: service.generate_word_cards(["hello"]), {"words": [card]}),
                (lambda: service.upgrade_word_cards([card]), {"words": [card]}),
                (lambda: service.translate_examples([card]), {"translations": ["안녕하세요."]}),
                (lambda: service.translate_sentence("Hello there."), {"meaning": "안녕하세요."}),
                (lambda: service.generate_story([], "2026-11-25"), {"title": "인사", "context": "상황", "turns": []}),
                (lambda: service.evaluate_answer("hello", "안녕", "인사"), {"is_correct": True, "feedback": "정답"}),
            ]
            for invoke, payload in cases:
                with self.subTest(payload=payload):
                    create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])
                    invoke()
                    self.assertEqual(create.call_args.kwargs["model"], "gpt-6-luna")
                    self.assertEqual(create.call_args.kwargs["reasoning_effort"], "none")
                    self.assertNotIn("temperature", create.call_args.kwargs)

    def test_explicit_model_overrides_keep_existing_options(self):
        config = {"OPENAI_API_KEY": "test-key", "OPENAI_WORD_MODEL": "gpt-5.4-mini", "OPENAI_QUIZ_MODEL": "gpt-5.4-mini", "OPENAI_STORY_MODEL": "gpt-6-luna"}
        with patch.dict(os.environ, config, clear=True), patch("app.openai_client.OpenAI"):
            service = OpenAIService()
        self.assertEqual(service._generation_options(service.word_model, 0.2), {"temperature": 0.2})
        self.assertEqual(service._generation_options(service.story_model, 0.8), {"reasoning_effort": "none"})


if __name__ == "__main__":
    unittest.main()
