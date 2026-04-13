from __future__ import annotations

import os

import networkx as nx
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
TIMEOUT = 60
NODE_COLORS = {
    "word": "#1d4ed8",
}
EDGE_COLORS = {
    "similar_to": "rgba(59, 130, 246, 0.35)",
}

st.set_page_config(page_title="Agentic Voca", page_icon="📚", layout="wide")


def api_get(path: str) -> requests.Response:
    return requests.get(f"{BACKEND_URL}{path}", timeout=TIMEOUT)


def api_post(path: str, payload: dict) -> requests.Response:
    return requests.post(f"{BACKEND_URL}{path}", json=payload, timeout=TIMEOUT)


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


def render_input_page() -> None:
    st.subheader("영단어 입력")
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
        with st.spinner("뜻, 예문, 임베딩을 생성하고 있습니다..."):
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
    st.subheader("암기장")
    st.caption("단어를 먼저 떠올려보고, 뜻과 해석은 필요할 때 펼쳐서 확인할 수 있습니다.")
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
            header_col, graduate_col, delete_col = st.columns([7, 2, 2])
            with header_col:
                st.markdown(f"### {index}. {word['word']}")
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
    st.subheader("퀴즈")
    st.caption("단어를 보고 뜻을 입력해보세요. 정오답 결과는 다음 출제 우선순위에 반영됩니다.")

    if "quiz_word" not in st.session_state:
        st.session_state.quiz_word = None
    if "quiz_result" not in st.session_state:
        st.session_state.quiz_result = None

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
        user_answer = st.text_input("뜻 입력", placeholder="예: 안녕, 인사")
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
            st.rerun()


def build_graph_figure(payload: dict) -> go.Figure | None:
    return _build_graph_figure(payload, highlighted_node_id=None)


def _build_graph_figure(payload: dict, highlighted_node_id: int | None) -> go.Figure | None:
    if not payload["nodes"]:
        return None

    graph = nx.Graph()
    for node in payload["nodes"]:
        graph.add_node(
            node["id"],
            label=node["label"],
            node_type=node["node_type"],
            meaning=node.get("meaning", ""),
            wrong_count=node.get("wrong_count", 0),
            correct_count=node.get("correct_count", 0),
            quiz_priority=node.get("quiz_priority", 0),
            degree_centrality=node["degree_centrality"],
            mastery_score=node.get("mastery_score"),
            attempts=node.get("attempts", 0),
        )
    for link in payload["links"]:
        graph.add_edge(
            link["source"],
            link["target"],
            weight=link["weight"],
            relation=link["relation"],
        )

    positions = nx.spring_layout(graph, seed=7, weight="weight", k=1.1)
    word_priority_values = [
        data["quiz_priority"]
        for _, data in graph.nodes(data=True)
        if data["node_type"] == "word"
    ]
    min_priority = min(word_priority_values) if word_priority_values else 0
    max_priority = max(word_priority_values) if word_priority_values else 1
    priority_span = max(max_priority - min_priority, 1)
    highlighted_neighbors = (
        set(graph.neighbors(highlighted_node_id))
        if highlighted_node_id is not None and highlighted_node_id in graph
        else set()
    )

    edge_traces: list[go.Scatter] = []
    for source, target, attributes in graph.edges(data=True):
        x0, y0 = positions[source]
        x1, y1 = positions[target]
        similarity = attributes["weight"]
        relation = attributes["relation"]
        is_highlighted_edge = highlighted_node_id is not None and (
            source == highlighted_node_id or target == highlighted_node_id
        )
        edge_traces.append(
            go.Scatter(
                x=[x0, x1, None],
                y=[y0, y1, None],
                mode="lines",
                line={
                    "width": max(1.2, similarity * 4.8) if is_highlighted_edge else max(0.8, similarity * 3.4),
                    "color": "rgba(245, 158, 11, 0.95)"
                    if is_highlighted_edge
                    else EDGE_COLORS.get(relation, "rgba(100, 116, 139, 0.18)"),
                },
                hoverinfo="text",
                text=[f"{relation} · strength {similarity:.3f}"] * 2 + [None],
                showlegend=False,
            )
        )

    node_x: list[float] = []
    node_y: list[float] = []
    node_text: list[str] = []
    node_color: list[str] = []
    node_opacity: list[float] = []
    node_size: list[float] = []
    node_labels: list[str] = []
    word_node_count = sum(1 for _, data in graph.nodes(data=True) if data["node_type"] == "word")
    for node_id, attributes in graph.nodes(data=True):
        x, y = positions[node_id]
        node_x.append(x)
        node_y.append(y)
        node_type = attributes["node_type"]
        if highlighted_node_id is None:
            node_color.append(NODE_COLORS.get(node_type, "#475569"))
            node_opacity.append(0.95)
        elif node_id == highlighted_node_id:
            node_color.append("#f59e0b")
            node_opacity.append(1.0)
        elif node_id in highlighted_neighbors:
            node_color.append("#0f766e")
            node_opacity.append(0.98)
        else:
            node_color.append("#cbd5e1")
            node_opacity.append(0.35)
        normalized_priority = (attributes["quiz_priority"] - min_priority) / priority_span
        base_size = 16 + normalized_priority * 10
        if node_id == highlighted_node_id:
            node_size.append(base_size + 8)
        elif node_id in highlighted_neighbors:
            node_size.append(base_size + 4)
        else:
            node_size.append(base_size)
        show_label = word_node_count <= 28 or node_id == highlighted_node_id or node_id in highlighted_neighbors
        node_labels.append(attributes["label"] if show_label else "")
        mastery_label = (
            f"{attributes['mastery_score'] * 100:.0f}%"
            if attributes["mastery_score"] is not None
            else "미응시"
        )
        node_text.append(
            "<br>".join(
                [
                    f"<b>{attributes['label']}</b>",
                    f"뜻: {attributes['meaning']}",
                    f"정답 {attributes['correct_count']} / 오답 {attributes['wrong_count']}",
                    f"풀이 수 {attributes['attempts']}",
                    f"복습 우선순위 {attributes['quiz_priority']}",
                    f"중심성 {attributes['degree_centrality']}",
                    f"숙련도 {mastery_label}",
                ]
            )
        )

    node_trace = go.Scatter(
        x=node_x,
        y=node_y,
        mode="markers+text",
        text=node_labels,
        customdata=[node_id for node_id, _ in graph.nodes(data=True)],
        textposition="top center",
        textfont={"color": "#0f172a", "size": 12},
        hovertext=node_text,
        hoverinfo="text",
        marker={
            "size": node_size,
            "color": node_color,
            "line": {"width": 2, "color": "#e2e8f0"},
            "opacity": node_opacity,
        },
        showlegend=False,
    )

    return go.Figure(
        data=[*edge_traces, node_trace],
        layout=go.Layout(
            title="Semantic Vocabulary Graph",
            showlegend=False,
            margin={"l": 20, "r": 20, "t": 60, "b": 20},
            xaxis={"showgrid": False, "zeroline": False, "visible": False},
            yaxis={"showgrid": False, "zeroline": False, "visible": False},
            plot_bgcolor="#f8fafc",
            paper_bgcolor="#f8fafc",
            hoverlabel={"bgcolor": "#ffffff", "font_color": "#0f172a"},
            font={"color": "#0f172a"},
        ),
    )


def _build_neighbor_table(payload: dict, highlighted_node_id: int) -> pd.DataFrame:
    node_map = {node["id"]: node for node in payload["nodes"]}
    neighbor_rows: list[dict[str, object]] = []
    for link in payload["links"]:
        if link["source"] == highlighted_node_id:
            neighbor = node_map.get(link["target"])
        elif link["target"] == highlighted_node_id:
            neighbor = node_map.get(link["source"])
        else:
            continue

        if not neighbor:
            continue
        neighbor_rows.append(
            {
                "연결 단어": neighbor["label"],
                "뜻": neighbor.get("meaning"),
                "유사도": link["weight"],
                "복습 우선순위": neighbor.get("quiz_priority"),
            }
        )

    if not neighbor_rows:
        return pd.DataFrame(columns=["연결 단어", "뜻", "유사도", "복습 우선순위"])
    return pd.DataFrame(neighbor_rows).sort_values(by="유사도", ascending=False)


def render_graph_page() -> None:
    st.subheader("Graph")
    st.caption("비슷한 뜻과 맥락을 가진 단어끼리 연결한 단순 의미 그래프입니다.")
    response = api_get("/api/graph")
    response.raise_for_status()
    payload = response.json()

    if not payload["nodes"]:
        st.info("그래프를 그릴 단어가 없습니다.")
        return

    stats = payload["stats"]
    metric_columns = st.columns(3)
    metric_columns[0].metric("단어 수", stats["word_count"])
    metric_columns[1].metric("연결 수", stats["link_count"])
    metric_columns[2].metric("평균 유사도", stats["average_similarity"])

    if "selected_graph_node_id" not in st.session_state:
        st.session_state.selected_graph_node_id = None

    selected_node_id = st.session_state.selected_graph_node_id

    figure = _build_graph_figure(payload, highlighted_node_id=selected_node_id)
    if figure is None:
        st.info("그래프를 준비하지 못했습니다.")
        return
    st.caption("노드를 클릭하면 연결된 단어를 강조해서 보여줍니다.")
    event = st.plotly_chart(
        figure,
        use_container_width=True,
        key="semantic_graph",
        on_select="rerun",
        selection_mode="points",
    )

    clicked_node_id = None
    for point in event.selection.get("points", []) if event else []:
        customdata = point.get("customdata")
        if customdata is None:
            continue
        clicked_node_id = customdata
        break

    if clicked_node_id is not None and clicked_node_id != st.session_state.selected_graph_node_id:
        st.session_state.selected_graph_node_id = clicked_node_id
        st.rerun()

    action_columns = st.columns([2, 8])
    with action_columns[0]:
        if st.button("선택 해제", use_container_width=True):
            st.session_state.selected_graph_node_id = None
            st.rerun()

    if selected_node_id is None:
        st.caption("노드가 가까울수록 의미나 사용 맥락이 비슷합니다.")
    else:
        st.caption("주황색은 선택한 단어, 초록색은 직접 연결된 단어입니다.")
        neighbor_frame = _build_neighbor_table(payload, selected_node_id)
        st.dataframe(neighbor_frame, use_container_width=True, hide_index=True)

    node_frame = pd.DataFrame(
        [
            {
                "단어": node["label"],
                "뜻": node.get("meaning"),
                "복습 우선순위": node.get("quiz_priority"),
                "중심성": node["degree_centrality"],
            }
            for node in payload["nodes"]
        ]
    ).sort_values(by=["복습 우선순위", "중심성"], ascending=[False, False])

    with st.expander("그래프 상세 데이터"):
        st.dataframe(node_frame, use_container_width=True, hide_index=True)


def main() -> None:
    st.title("Agentic Voca")
    st.write("입력한 영단어를 저장하고, 암기장과 퀴즈, 의미 그래프로 학습하는 앱입니다.")

    page = st.sidebar.radio(
        "메뉴",
        ["암기장", "오답노트", "단어 입력", "퀴즈", "Graph"],
        index=0,
    )

    if page == "암기장":
        render_notebook_page()
    elif page == "오답노트":
        render_wrong_notes_page()
    elif page == "단어 입력":
        render_input_page()
    elif page == "퀴즈":
        render_quiz_page()
    else:
        render_graph_page()


if __name__ == "__main__":
    main()
