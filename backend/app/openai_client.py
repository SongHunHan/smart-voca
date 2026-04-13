from __future__ import annotations

import json
import os
from typing import Any

from openai import OpenAI


class OpenAIService:
    def __init__(self) -> None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured.")

        self.client = OpenAI(api_key=api_key)
        self.word_model = os.getenv("OPENAI_WORD_MODEL", "gpt-4.1-mini")
        self.embedding_model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
        self.quiz_model = os.getenv("OPENAI_QUIZ_MODEL", self.word_model)

    def generate_word_cards(self, words: list[str]) -> list[dict[str, str]]:
        prompt = f"""
You are helping a Korean learner memorize English vocabulary.
Return valid JSON only with this shape:
{{
  "words": [
    {{
      "word": "hello",
      "meaning": "안녕, 인사하다",
      "example": "Hello, how are you today?",
      "example_translation": "안녕, 오늘 어떻게 지내?",
      "concept_label": "greeting",
      "domain_label": "daily conversation"
    }}
  ]
}}

Rules:
- Keep the same order as the input words.
- `meaning` must be Korean and concise.
- `example` must be a natural, specific, medium-length English example that is genuinely useful for memorization.
- Prefer examples that would feel relevant to a software engineer, AI developer, product builder, or technical workplace when that usage is natural for the word.
- If a technical context feels forced, choose the most realistic everyday context instead.
- Avoid overly short textbook examples like "I like apples."
- Aim for about 12-24 words.
- `example_translation` must be a natural Korean translation of the example sentence.
- `concept_label` must be a short English concept such as "deployment", "error handling", "greeting", "decision making".
- `domain_label` must be a short English usage domain such as "software engineering", "ai research", "daily conversation", "team collaboration".
- No markdown, no commentary.

Input words:
{json.dumps(words, ensure_ascii=False)}
""".strip()

        response = self.client.chat.completions.create(
            model=self.word_model,
            temperature=0.2,
            messages=[
                {
                    "role": "system",
                    "content": "You write structured vocabulary cards as strict JSON.",
                },
                {"role": "user", "content": prompt},
            ],
        )
        content = response.choices[0].message.content or ""
        payload = self._extract_json(content)
        cards = payload.get("words", [])
        if len(cards) != len(words):
            raise ValueError("OpenAI did not return the expected number of word cards.")
        return cards

    def upgrade_word_cards(self, items: list[dict[str, str]]) -> list[dict[str, str]]:
        prompt = f"""
You improve vocabulary cards for a Korean learner.
Return valid JSON only with this shape:
{{
  "words": [
    {{
      "word": "deploy",
      "example": "We should deploy the fix after running one more integration test on the staging server.",
      "example_translation": "스테이징 서버에서 통합 테스트를 한 번 더 돌린 뒤 그 수정 사항을 배포해야 한다.",
      "concept_label": "deployment",
      "domain_label": "software engineering"
    }}
  ]
}}

Rules:
- Keep the same order as the input.
- Keep each example faithful to the word's meaning.
- Write one strong, specific, medium-length example per word.
- Prefer software, AI, product, engineering, debugging, data, or collaboration contexts when natural.
- If the word is not suited to a technical context, use the most natural everyday context instead.
- Avoid examples that are too short, generic, or repetitive.
- Aim for about 12-24 words.
- `example_translation` must be a natural Korean translation.
- `concept_label` must be a short English concept.
- `domain_label` must be a short English usage domain.
- No markdown, no commentary.

Input:
{json.dumps(items, ensure_ascii=False)}
""".strip()

        response = self.client.chat.completions.create(
            model=self.word_model,
            temperature=0.3,
            messages=[
                {
                    "role": "system",
                    "content": "You improve vocabulary examples and return strict JSON only.",
                },
                {"role": "user", "content": prompt},
            ],
        )
        content = response.choices[0].message.content or ""
        payload = self._extract_json(content)
        cards = payload.get("words", [])
        if len(cards) != len(items):
            raise ValueError("OpenAI did not return the expected number of upgraded word cards.")
        return cards

    def translate_examples(self, items: list[dict[str, str]]) -> list[str]:
        prompt = f"""
You translate English vocabulary example sentences into natural Korean.
Return valid JSON only with this shape:
{{
  "translations": [
    "안녕, 오늘 어떻게 지내?"
  ]
}}

Rules:
- Keep the same order as the input.
- Translate naturally into Korean.
- No markdown, no commentary.

Input:
{json.dumps(items, ensure_ascii=False)}
""".strip()

        response = self.client.chat.completions.create(
            model=self.word_model,
            temperature=0.1,
            messages=[
                {
                    "role": "system",
                    "content": "You translate example sentences and return strict JSON only.",
                },
                {"role": "user", "content": prompt},
            ],
        )
        content = response.choices[0].message.content or ""
        payload = self._extract_json(content)
        translations = payload.get("translations", [])
        if len(translations) != len(items):
            raise ValueError("OpenAI did not return the expected number of translations.")
        return [str(item).strip() for item in translations]

    def generate_embeddings(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embeddings.create(
            model=self.embedding_model,
            input=texts,
        )
        return [item.embedding for item in response.data]

    def evaluate_answer(self, word: str, meaning: str, user_answer: str) -> dict[str, Any]:
        prompt = f"""
Evaluate whether the learner's answer matches the meaning of the English word.
Return valid JSON only with this shape:
{{
  "is_correct": true,
  "feedback": "짧고 친절한 피드백"
}}

Word: {word}
Canonical meaning: {meaning}
Learner answer: {user_answer}

Judge by semantic equivalence, not exact wording.
""".strip()

        response = self.client.chat.completions.create(
            model=self.quiz_model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": "You are a strict but fair vocabulary quiz grader that returns JSON only.",
                },
                {"role": "user", "content": prompt},
            ],
        )
        content = response.choices[0].message.content or ""
        payload = self._extract_json(content)
        return {
            "is_correct": bool(payload.get("is_correct")),
            "feedback": str(payload.get("feedback", "")).strip() or "채점 결과를 확인해주세요.",
        }

    @staticmethod
    def _extract_json(content: str) -> dict[str, Any]:
        content = content.strip()
        if content.startswith("```"):
            parts = content.split("```")
            for part in parts:
                stripped = part.strip()
                if stripped.startswith("{") and stripped.endswith("}"):
                    return json.loads(stripped)
        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("No JSON object found in OpenAI response.")
        return json.loads(content[start : end + 1])
