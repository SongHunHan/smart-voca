from __future__ import annotations

import os

import pandas as pd
import requests
import streamlit as st

from pronunciation import render_pronunciation_button

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
TIMEOUT = 60

st.set_page_config(page_title="Agentic Voca", page_icon="📚", layout="wide")


def api_get(path: str, timeout: int = TIMEOUT) -> requests.Response:
    return requests.get(f"{BACKEND_URL}{path}", timeout=timeout)


def api_post(path: str, payload: dict, timeout: int = TIMEOUT) -> requests.Response:
    return requests.post(f"{BACKEND_URL}{path}", json=payload, timeout=timeout)


def api_patch(path: str, payload: dict) -> requests.Response:
    return requests.patch(f"{BACKEND_URL}{path}", json=payload, timeout=TIMEOUT)


def api_delete(path: str) -> requests.Response:
    return requests.delete(f"{BACKEND_URL}{path}", timeout=TIMEOUT)


def fetch_words(include_graduated: bool = False, only_graduated: bool = False) -> list[dict]:
    query = f"/api/words?include_graduated={'true' if include_graduated else 'false'}&only_graduated={'true' if only_graduated else 'false'}"
    response = api_get(query)
    response.raise_for_status()
    return response.json()


def fetch_wrong_notes(include_graduated: bool = False) -> list[dict]:
    query = f"/api/wrong-notes?include_graduated={'true' if include_graduated else 'false'}"
    response = api_get(query)
    response.raise_for_status()
    return response.json()


def api_error_message(response: requests.Response, fallback: str) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return fallback
    return detail if isinstance(detail, str) and detail else fallback


def render_input_page() -> None:
    st.subheader("단어 입력")
    st.caption("쉼표, 공백, 줄바꿈으로 여러 단어를 한 번에 넣을 수 있습니다.")
    raw_text = st.text_area(
        "단어 입력",
        placeholder="hi hello\napple, banana",
        height=180,
    )
    if st.button("암기 항목으로 저장", type="primary", use_container_width=True):
        if not raw_text.strip():
            st.warning("단어를 입력해주세요.")
            return
        with st.spinner("뜻과 예문을 생성하고 있습니다..."):
            response = api_post("/api/words/import", {"raw_text": raw_text})
        if response.ok:
            payload = response.json()
            added = payload["added"]
            skipped = payload["skipped"]
            if added:
                st.success(f"{len(added)}개 단어를 저장했습니다.")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "단어": item["word"],
                                "뜻": item["meaning"],
                                "예문": item["example"],
                            }
                            for item in added
                        ]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            if skipped:
                st.info(f"이미 저장된 단어: {', '.join(skipped)}")
        else:
            st.error(response.json().get("detail", "단어 저장 중 오류가 발생했습니다."))


def render_notebook_page() -> None:
    st.subheader("단어 암기장")
    st.caption("단어를 먼저 떠올려보고, 듣기 버튼으로 발음을 듣거나 뜻과 해석을 펼쳐서 확인할 수 있습니다.")
    view_mode = st.radio(
        "보기",
        ["학습 중 단어", "졸업 단어"],
        horizontal=True,
    )
    expand_meaning = st.checkbox("뜻 자동 펼치기", value=False)
    only_graduated = view_mode == "졸업 단어"
    words = fetch_words(only_graduated=only_graduated)
    if not words:
        if only_graduated:
            st.info("아직 졸업 처리한 단어가 없습니다.")
        else:
            st.info("먼저 단어를 등록해보세요.")
        return

    st.caption(f"총 {len(words)}개 단어")

    for index, word in enumerate(words, start=1):
        with st.container(border=True):
            header_col, listen_col, graduate_col, delete_col = st.columns([5, 2, 2, 2])
            with header_col:
                st.markdown(f"### {index}. {word['word']}")
            with listen_col:
                render_pronunciation_button(word["word"])
            with graduate_col:
                graduation_clicked = st.button(
                    "복귀" if word["is_graduated"] else "졸업",
                    key=f"graduate-word-{word['id']}",
                    use_container_width=True,
                )
            with delete_col:
                delete_clicked = st.button(
                    "삭제",
                    key=f"delete-word-{word['id']}",
                    use_container_width=True,
                )

            if graduation_clicked:
                response = api_patch(
                    f"/api/words/{word['id']}/graduation",
                    {"is_graduated": not word["is_graduated"]},
                )
                if response.ok:
                    status_label = "졸업 처리" if not word["is_graduated"] else "학습 목록으로 복귀"
                    st.success(f"`{word['word']}` 단어를 {status_label}했습니다.")
                    st.rerun()
                else:
                    st.error(response.json().get("detail", "졸업 상태 변경 중 오류가 발생했습니다."))

            if delete_clicked:
                response = api_delete(f"/api/words/{word['id']}")
                if response.ok:
                    st.success(f"`{word['word']}` 단어를 삭제했습니다.")
                    st.rerun()
                else:
                    st.error(response.json().get("detail", "단어 삭제 중 오류가 발생했습니다."))

            with st.expander("뜻 보기", expanded=expand_meaning):
                st.write(word["meaning"])
            st.markdown(f"**예문**  \n_{word['example']}_")

            with st.expander("해석 펼치기"):
                translation = word["example_translation"].strip()
                if translation:
                    st.write(translation)
                else:
                    st.info("예문 해석을 아직 준비하지 못했습니다.")

            st.caption(
                f"정답 {word['correct_count']} · 오답 {word['wrong_count']} · 연속 {word['current_streak']}"
            )


def render_wrong_notes_page() -> None:
    st.subheader("오답노트")
    st.caption("틀린 단어를 모아서 다시 보는 페이지입니다.")
    include_graduated = st.checkbox("졸업한 단어도 보기", value=False)
    notes = fetch_wrong_notes(include_graduated=include_graduated)
    if not notes:
        st.info("아직 오답노트에 들어온 단어가 없습니다.")
        return

    st.caption(f"총 {len(notes)}개 단어")
    for index, note in enumerate(notes, start=1):
        with st.container(border=True):
            header_col, action_col = st.columns([8, 2])
            with header_col:
                status_suffix = " (졸업)" if note["is_graduated"] else ""
                st.markdown(f"### {index}. {note['word']}{status_suffix}")
            with action_col:
                graduation_clicked = st.button(
                    "복귀" if note["is_graduated"] else "졸업",
                    key=f"wrong-note-graduate-{note['id']}",
                    use_container_width=True,
                )

            if graduation_clicked:
                response = api_patch(
                    f"/api/words/{note['id']}/graduation",
                    {"is_graduated": not note["is_graduated"]},
                )
                if response.ok:
                    status_label = "졸업 처리" if not note["is_graduated"] else "학습 목록으로 복귀"
                    st.success(f"`{note['word']}` 단어를 {status_label}했습니다.")
                    st.rerun()
                else:
                    st.error(response.json().get("detail", "졸업 상태 변경 중 오류가 발생했습니다."))

            st.markdown(f"**뜻**  \n{note['meaning']}")
            st.markdown(f"**예문**  \n_{note['example']}_")
            with st.expander("예문 해석 보기"):
                st.write(note["example_translation"])

            st.markdown(f"**최근 오답 답안**  \n{note['last_wrong_answer'] or '-'}")
            st.markdown(f"**최근 피드백**  \n{note['last_wrong_feedback'] or '-'}")
            st.caption(
                f"누적 오답 {note['wrong_count']} · 누적 정답 {note['correct_count']} · 최근 오답 시각 {note['last_wrong_at'] or '-'}"
            )


def render_quiz_page() -> None:
    st.subheader("단어 퀴즈")
    st.caption("단어를 보고 뜻을 입력해보세요. 정오답 결과는 다음 출제 우선순위에 반영됩니다.")

    if "quiz_word" not in st.session_state:
        st.session_state.quiz_word = None
    if "quiz_result" not in st.session_state:
        st.session_state.quiz_result = None
    if "quiz_question_index" not in st.session_state:
        st.session_state.quiz_question_index = 0

    if st.session_state.quiz_word is None:
        response = api_get("/api/quiz/next")
        response.raise_for_status()
        st.session_state.quiz_word = response.json()
        st.session_state.quiz_result = None

    quiz_word = st.session_state.quiz_word
    if not quiz_word:
        st.info("등록된 단어가 없습니다. 먼저 단어를 추가해주세요.")
        return

    st.markdown(f"### `{quiz_word['word']}`")
    st.write(
        f"누적 정답 {quiz_word['correct_count']}회 / 오답 {quiz_word['wrong_count']}회 / 우선순위 {quiz_word['priority_score']}"
    )

    with st.form("quiz_form", clear_on_submit=False):
        user_answer = st.text_input(
            "뜻 입력",
            placeholder="예: 안녕, 인사",
            key=f"quiz_answer_{st.session_state.quiz_question_index}",
        )
        submitted = st.form_submit_button("정답 확인", use_container_width=True)

    if submitted:
        if not user_answer.strip():
            st.warning("뜻을 입력해주세요.")
        else:
            response = api_post(
                "/api/quiz/answer",
                {"word_id": quiz_word["id"], "user_answer": user_answer},
            )
            if response.ok:
                st.session_state.quiz_result = response.json()
            else:
                st.error(response.json().get("detail", "채점 중 오류가 발생했습니다."))

    result = st.session_state.quiz_result
    if result:
        if result["is_correct"]:
            st.success(result["feedback"])
        else:
            st.error(result["feedback"])
        st.write(f"정답 의미: {result['canonical_meaning']}")

        if st.button("다음 문제", type="primary", use_container_width=True):
            response = api_get("/api/quiz/next")
            response.raise_for_status()
            st.session_state.quiz_word = response.json()
            st.session_state.quiz_result = None
            st.session_state.quiz_question_index += 1
            st.rerun()


def render_sentence_input_page() -> None:
    st.subheader("문장 입력")
    st.caption("암기할 영어 문장을 하나씩 저장하세요. 한국어 뜻을 비워두면 자동으로 번역합니다.")
    with st.form("sentence_input_form", clear_on_submit=False):
        sentence = st.text_area(
            "영어 문장",
            placeholder="Could you recommend a good restaurant nearby?",
            height=120,
            max_chars=1000,
        )
        meaning = st.text_area(
            "한국어 뜻 (선택)",
            placeholder="근처에 좋은 식당을 추천해 주시겠어요?",
            height=100,
            max_chars=2000,
        )
        category = st.selectbox("분류", ["일상 영어", "비즈니스 영어", "여행 영어", "기타"])
        submitted = st.form_submit_button("문장 저장", type="primary", use_container_width=True)

    if not submitted:
        return
    if not sentence.strip():
        st.warning("영어 문장을 입력해주세요.")
        return

    try:
        with st.spinner("문장을 저장하고 있습니다..."):
            response = api_post(
                "/api/sentences/import",
                {"sentence": sentence, "meaning": meaning, "category": category},
                timeout=120,
            )
        if not response.ok:
            st.error(api_error_message(response, "문장 저장 중 오류가 발생했습니다."))
            return
        payload = response.json()
    except requests.RequestException:
        st.error("문장을 저장하지 못했습니다. 서버 연결을 확인한 뒤 다시 시도해주세요.")
        return

    if payload["created"]:
        st.success("문장을 저장했습니다. 문장 암기장에서 학습할 수 있습니다.")
    else:
        st.info("이미 저장된 문장입니다. 문장 암기장에서 확인해주세요.")
    with st.container(border=True):
        st.text(payload["sentence"]["sentence"])
        st.write(payload["sentence"]["meaning"])


def render_sentence_notebook_page() -> None:
    st.subheader("문장 암기장")
    st.caption("한국어 뜻을 보고 영어 문장을 떠올린 뒤, 영어를 펼쳐 확인해보세요. 외운 문장은 졸업할 수 있습니다.")
    view_mode = st.radio(
        "보기",
        ["학습 중 문장", "졸업 문장"],
        horizontal=True,
        key="sentence_view_mode",
    )
    expand_english = st.checkbox("영어 자동 펼치기", value=False, key="sentence_expand_english")
    only_graduated = view_mode == "졸업 문장"
    query = f"/api/sentences?include_graduated=false&only_graduated={'true' if only_graduated else 'false'}"
    try:
        response = api_get(query)
        if not response.ok:
            st.error(api_error_message(response, "문장 목록을 불러오지 못했습니다."))
            return
        sentences = response.json()
    except requests.RequestException:
        st.error("문장 목록을 불러오지 못했습니다. 서버 연결을 확인해주세요.")
        return

    if not sentences:
        st.info("아직 졸업 처리한 문장이 없습니다." if only_graduated else "문장 입력 메뉴에서 영어 문장을 먼저 저장해주세요.")
        return

    st.caption(f"총 {len(sentences)}개 문장")
    for index, sentence in enumerate(sentences, start=1):
        with st.container(border=True):
            st.caption(f"{index}. {sentence['category']}")
            st.text(sentence["meaning"])
            listen_col, graduate_col, delete_col, _ = st.columns([2, 2, 2, 5])
            with listen_col:
                render_pronunciation_button(sentence["sentence"])
            with graduate_col:
                graduation_clicked = st.button(
                    "복귀" if sentence["is_graduated"] else "졸업",
                    key=f"graduate-sentence-{sentence['id']}",
                    use_container_width=True,
                )
            with delete_col:
                delete_clicked = st.button(
                    "삭제", key=f"delete-sentence-{sentence['id']}", use_container_width=True
                )
            try:
                if graduation_clicked:
                    response = api_patch(
                        f"/api/sentences/{sentence['id']}/graduation",
                        {"is_graduated": not sentence["is_graduated"]},
                    )
                    if response.ok:
                        st.rerun()
                    st.error(api_error_message(response, "졸업 상태를 변경하지 못했습니다."))
                if delete_clicked:
                    response = api_delete(f"/api/sentences/{sentence['id']}")
                    if response.ok:
                        st.rerun()
                    st.error(api_error_message(response, "문장을 삭제하지 못했습니다."))
            except requests.RequestException:
                st.error("변경 사항을 저장하지 못했습니다. 서버 연결을 확인한 뒤 다시 시도해주세요.")

            with st.expander("영어 보기", expanded=expand_english):
                st.text(sentence["sentence"])


@st.fragment(run_every="60s")
def render_daily_story() -> None:
    try:
        with st.spinner("오늘의 스토리를 준비하고 있습니다..."):
            response = api_get("/api/stories/today", timeout=120)
        if not response.ok:
            st.error(api_error_message(response, "스토리를 준비하지 못했습니다. 잠시 후 다시 시도해주세요."))
            return
        story = response.json()
    except requests.RequestException:
        st.error("스토리를 불러오지 못했습니다. 잠시 후 다시 시도해주세요.")
        return

    if not story:
        st.info("학습 중 문장이 2개 이상 필요합니다. 문장 입력 메뉴에서 문장을 저장해주세요.")
        return

    st.caption(f"{story['story_date']} · 한국 시간(KST) 기준 오늘의 스토리")
    st.text(story["title"])
    st.text(story["context"])
    speakers = list(dict.fromkeys(turn["speaker"] for turn in story["turns"]))
    target_index = 0
    for index, turn in enumerate(story["turns"]):
        role = "user" if speakers.index(turn["speaker"]) % 2 == 0 else "assistant"
        with st.chat_message(role):
            st.text(turn["speaker"])
            if turn["sentence_id"] is not None:
                target_index += 1
                st.caption(f"암기 문장 {target_index} · 한국어 뜻을 보고 영어 문장을 떠올려보세요.")
                st.write(turn["translation"])
                revealed = st.toggle(
                    "문장 보기",
                    key=f"story-reveal-{story['story_date']}-{index}",
                    help="켜면 영어 문장이 보이고, 끄면 다시 가려집니다.",
                )
                if revealed:
                    st.text(turn["text"])
                    listen_col, _ = st.columns([2, 8])
                    with listen_col:
                        render_pronunciation_button(turn["text"])
            else:
                st.text(turn["text"])
                with st.expander("해석 보기"):
                    st.write(turn["translation"])


def render_story_quiz_page() -> None:
    st.subheader("스토리 퀴즈")
    st.caption("저장한 문장이 들어간 대화를 읽어보세요. 가려진 문장은 클릭해서 확인하고 다시 숨길 수 있습니다.")
    st.caption("한국 시간(KST)으로 매일 새로운 스토리를 준비합니다. 같은 날에는 같은 스토리로 복습합니다.")
    render_daily_story()


def main() -> None:
    st.title("Agentic Voca")
    st.write("영단어와 영어 문장을 저장하고, 암기장과 퀴즈로 학습하는 앱입니다.")
    pages = {
        "단어 암기장": render_notebook_page,
        "단어 퀴즈": render_quiz_page,
        "문장 암기장": render_sentence_notebook_page,
        "스토리 퀴즈": render_story_quiz_page,
        "단어 입력": render_input_page,
        "문장 입력": render_sentence_input_page,
        "오답노트": render_wrong_notes_page,
    }
    page = st.sidebar.radio("메뉴", list(pages), index=0)
    try:
        pages[page]()
    except requests.Timeout:
        st.error("서버 응답이 지연되고 있습니다. 잠시 후 다시 시도해주세요.")
    except requests.RequestException:
        st.error("서버에 연결하지 못했습니다. 잠시 후 다시 시도해주세요.")


if __name__ == "__main__":
    main()
