# 일제강점기 한국사 학습 도우미

1910년 8월부터 1945년 8월까지의 한국사를 질문하는 대화형 학습 도우미입니다. 역사 사실을 묻는 질문에는 모델이 자료 검색 도구를 선택해 Supabase 역사 인덱스에서 근거를 찾고, 답변 아래에 호출한 도구와 검색 결과를 보여 줍니다. 공부 계획이나 암기법처럼 역사 자료가 필요 없는 요청에는 검색 도구를 호출하지 않습니다.

## 실행

Python 3.11 이상과 `uv`가 필요합니다.

```powershell
uv sync
Copy-Item .env.example .env
# .env에 UPSTAGE_API_KEY와 SUPABASE_DB_URL을 설정
uv run streamlit run app.py
```

키는 로컬 `.env` 또는 배포 환경의 Streamlit Secrets에서 읽습니다. 키를 코드, 로그, README, Git에 넣지 마세요.

## 자료와 검색

Supabase `gojeung_history_chunks_v1`의 역사 자료를 사용합니다. 이번에 추가한 국가보훈부 공훈전자사료관 「이달의 독립운동가」 기록은 2019년 유관순, 김마리아, 손병희, 안창호, 박은식 5건입니다. 이 다섯 자료는 모두 71개 청크로 색인했습니다. 원문 API의 이용 조건과 조회 방식은 [공식 API 안내](https://e-gonghun.mpva.go.kr/user/IndepCrusaderOpenAPI.do?goTocode=50004)에서 확인할 수 있습니다.

## 주말 과제: 도구 연결

- 붙인 기능: 일제강점기 한국사 질문 답변
- 도구 이름: `search_history_sources`
- 도구 설명(docstring): “일제강점기 한국사 질문에 필요한 자료를 1910년 8월부터 1945년 8월까지 검색한다.”

| **번호** | **넣은 입력(요약)** | **부른 도구** | **도구 결과** | **직접 센 값이나 원문** | **막힌 곳** |
| :----- | :---------------- | :----------- | :----------- | :---------------- | :------- |
| 1 | 유관순의 3·1운동 활동을 자료를 찾아 설명해 달라는 질문 | `search_history_sources` | 유관순 기록의 아우내 장터 만세운동 관련 내용 | 국가보훈부 API 원문 `ACHIVEMENT` | 없음 |
| 2 | 김마리아가 참여한 독립운동과 활동 내용을 알려 달라는 질문 | `search_history_sources` | 김마리아 기록의 항일운동 활동 내용 | 국가보훈부 API 원문 `ACHIVEMENT`, 운동계열 `국내항일` | 없음 |
| 3 | 일제강점기 한국사 복습 계획을 3일 일정으로 짜 달라는 요청 | 없음 | - | - | 없음 |

![공개 앱의 도구 호출과 검색 결과](images/tool-call-public.png)

### 핵심 개념

- 답: 모델은 질문이 역사 사실을 확인해야 하는지 판단하고, 필요하면 검색어를 정합니다. 내 코드는 `src/history_tutor.py`의 `search_history_sources()`에서 시기 범위를 정해 Supabase 검색을 부르고 검색 결과를 답변 단계에 돌려줍니다. 검색 도구를 부르지 않는 요청에서는 Supabase 검색을 열지 않습니다. `app.py`는 답 아래에 도구 이름과 반환된 원문 청크를 표시합니다.

도구 구현: [`src/history_tutor.py`](src/history_tutor.py)
대화 화면: [`app.py`](app.py)
자료 검색: [`src/supabase_history.py`](src/supabase_history.py)

## 검사

```powershell
uv run pytest -q
```
