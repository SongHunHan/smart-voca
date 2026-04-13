# Smart Voca

AI를 활용해 영단어를 정리하고, 퀴즈와 오답노트로 복습할 수 있는 영어 단어 암기 앱입니다.

`Streamlit + FastAPI + OpenAI API + SQLite + Docker Compose`로 구성했습니다.

## 화면 예시

<p align="center">
  <img src="docs/images/notebook-sample.png" alt="암기장 샘플" width="32%" />
  <img src="docs/images/quiz-sample.png" alt="퀴즈 샘플" width="32%" />
  <img src="docs/images/graph-sample.png" alt="그래프 샘플" width="32%" />
</p>

## 주요 기능

- 공백, 쉼표, 줄바꿈으로 여러 단어 한 번에 입력
- 뜻, 예문, 예문 해석 자동 생성
- 카드형 암기장
- 정답/오답 기록이 남는 퀴즈
- 틀린 단어만 다시 보는 오답노트
- 외운 단어를 숨겨두는 `졸업 / 복귀`
- 의미가 비슷한 단어를 보는 그래프
- SQLite 기반 로컬 영속 저장

## 사용 흐름

1. 영단어를 입력합니다
2. 암기장에서 뜻과 예문을 읽습니다
3. 퀴즈로 뜻을 확인합니다
4. 오답노트로 틀린 단어를 다시 봅니다
5. 충분히 외운 단어는 졸업 처리합니다

## 기술 스택

- Frontend: Streamlit
- Backend: FastAPI
- AI: OpenAI API
- Storage: SQLite
- Infra: Docker Compose

## 빠른 시작

```bash
cp .env.example .env
docker compose up --build
```

접속 주소:

- 앱: `http://localhost:8501`
- API 문서: `http://localhost:8000/docs`

## 환경 변수

```env
OPENAI_API_KEY=your_openai_api_key
OPENAI_WORD_MODEL=gpt-4.1-mini
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_QUIZ_MODEL=gpt-4.1-mini
```

## 데이터 저장

- 모든 학습 데이터는 `data/voca.db`에 저장됩니다
- `docker compose down` 후 다시 실행해도 유지됩니다
- `data/` 폴더는 git에 포함되지 않으므로 개인 학습 데이터는 커밋되지 않습니다

## 졸업과 삭제의 차이

- `졸업`: 학습 목록에서는 숨기지만 기록은 유지합니다
- `복귀`: 졸업한 단어를 다시 학습 목록으로 되돌립니다
- `삭제`: 단어와 관련 퀴즈 기록을 완전히 제거합니다

## 개발 메모

- 소스 코드는 컨테이너에 bind mount 되어 바로 반영됩니다
- FastAPI는 reload 모드로 실행됩니다
- Streamlit도 저장 시 반영됩니다
- `requirements.txt` 또는 `Dockerfile`을 바꾸면 다시 빌드해야 합니다

## 프로젝트 구조

```text
backend/
  app/
frontend/
  app.py
data/
docker-compose.yml
```
