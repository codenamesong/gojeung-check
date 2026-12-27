# gojeung-check — 근대 한국사 시놉시스 고증 점검

한 줄 시놉시스를 원자적 주장으로 나누고, 1910년 8월~1945년 8월의 자료에서 근거를 찾아 항목별 판정과 인용문을 반환하는 로컬 프로토타입입니다.

## 현재 산출물

| 단계 | 산출물 | 상태 |
|---|---|---|
| P0 프로젝트 골격 | uv 환경, 설정, Pydantic 스키마, LLM 경계 | 완료 |
| P1 자료 변환 | 원문 51,146건, 청크 54,665개 | 완료 |
| P2 검색 | Upstage 임베딩, Supabase pgvector 하이브리드 RRF, 시기 필터 | 연도·주제별 배포 축소본 10,071개 청크를 전용 테이블에 적재 |
| P3~P5 판정 | 설정 중심 claim 추출, 핵심어 보조 검색, 근거 평가·안전장치, LangGraph, `check()` | 구현·단위 테스트 완료; 1932년 통역관 단건 점검에서 직제 근거 회수 확인 |
| P6 평가 | dev 초안과 12건 확장셋, 6종 지표, `llm_only`·`rag`·`rag_filter` 비교 | 세 시스템 모두 dev 31건 3회 평가 완료(ED05·ED06은 검토 보류로 제외); 전문가 골드 검토와 새 holdout 최종 평가는 남음 |
| P7 화면 | Streamlit 입력·전체 고증 요약·근거 카드·되묻기 | 전체 요약은 claim 판정만 집계하고, 근거 부족을 불가능으로 표현하지 않음 |

`data/processed/chunks.jsonl`에는 날짜가 확인된 《일제침략하 한국36년사》와 《자료대한민국사》의 청크가 있습니다. 사용자가 제공한 날짜 미상 《신편 한국사》 개요와 1876년 강화도 조약 원문은 `data/raw/reference/`에 보관하며 현재 색인에서 제외합니다. 1910년은 8월부터, 1945년은 8월까지 포함합니다.

한자 혼용 원문은 인용을 위해 그대로 보존합니다. 검색할 때만 제공된 역사 용어 시소러스의 한글 독음을 적용하고 한자 별칭도 검색합니다. 원문 속 한자 글자의 99.25%에 독음 대응이 있으며, 다의어는 최빈 독음이 틀릴 수 있습니다. 배포 검색은 Upstage 임베딩과 Supabase pgvector 하이브리드 검색을 사용하며, 로컬 E5 모델 파일은 필요하지 않습니다. Supabase에는 원본 54,665개 중 연도·주제별로 뽑은 10,071개 청크와 모든 당대 기록 69개를 올립니다. 각 원문 문서의 청크는 함께 보존하고, 출처나 날짜가 다른 문서는 합치지 않습니다.

추가로 제공받은 [한국근현대인물자료](https://www.data.go.kr/data/15053626/fileData.do)는 범위 안의 날짜 명시 활동 49,697건(인물 13,953명)을 뽑아 별도 로컬 검색 DB에 저장했습니다. 인물 검색은 직업·활동 사례 후보만 기존 판정 흐름에 보태며, 특정 가상 인물이 실재했다고 단정하지 않습니다. [한국사연대기](https://www.data.go.kr/data/15155532/fileData.do)는 4,689개 구간 중 732개를 로컬 조사 목록으로 보관합니다. 본문에 특정 연도가 등장해도 사건일로 보지 않으므로 이 목록은 자동 판정 근거로 넣지 않았습니다. 두 원본 ZIP과 DB는 `.gitignore`에 따라 저장소에 커밋되지 않습니다. 자료별 이용 조건과 인덱싱 방식은 [추가 자료 확보 목록](docs/SOURCE_NEXT_BATCH.md), [명세](docs/SPEC.md)를 참고하세요.

인물자료 페이지에는 현재 2022년판이 표시되어 받은 2026년 파일판과 이용조건이 같은지 확인하지 못했습니다. 해당 판본의 조건을 확인할 때까지 인물 검색 결과는 원문 검토 후보로만 취급합니다.

검색은 Supabase pgvector의 전문 검색과 Upstage 벡터 검색을 RRF로 결합하고, 핵심 개념·지역·한자 표기 후보와 시기 필터를 적용합니다. 기관과 제도의 존재·운영·변동 질문은 앞뒤 시기에 대한 변동 근거를 별도로 검색합니다. 직접 근거 부재 시 후보를 확장하고 구체적 용어를 공유하는 다른 주장 후보를 재평가합니다. 필요하면 한국어 위키백과 보조 자료를 최대 2개 확인하며, 위키백과만으로 사실을 확정하지 않습니다. 화면에는 자료 유형·인용·출처를 표시합니다. 리랭커는 아직 사용하지 않습니다.

## 실행

Python 3.11 이상과 `uv`가 필요합니다. 프로젝트 루트에서 실행합니다.

```powershell
uv sync
Copy-Item .env.example .env
# .env의 UPSTAGE_API_KEY= 오른쪽에 본인의 Upstage 키를 직접 입력
# 고증 점검과 자료 질문 기능 모두 SUPABASE_DB_URL을 사용합니다.
uv run python -m scripts.create_supabase_subset  # 연도·주제별 배포용 축소본 생성
uv run python -m scripts.build_supabase_history_index  # Upstage 임베딩 API 호출 후 Supabase 적재
uv run python -m scripts.import_wikipedia  # 승인된 위키백과 문서 5건을 보조 자료로 갱신
uv run python -m scripts.run_check "1923년 5월 진주에서 형평사 창립 소식을 듣는다."
uv run streamlit run app.py
```

`LLM_MODEL`의 기본값은 Upstage `solar-pro-4`입니다. 고증 점검의 임베딩은 Upstage `solar-embedding-2` 계열을 사용하고 벡터 저장소는 Supabase의 전용 `gojeung_history_chunks_v1` 테이블입니다. 기존 자료 질문용 테이블은 그대로 분리해 둡니다. 배포용 축소본은 각 연도·주제별 비율을 유지하는 결정적 표본이며 dev/holdout 골드 내용은 표본 선정에 사용하지 않습니다. 키는 로컬에서는 `.env`, 배포 앱에서는 Streamlit Secrets의 `UPSTAGE_API_KEY`와 `SUPABASE_DB_URL`로 읽습니다. API 키를 대화·코드·로그·Git에 넣지 마세요. 색인은 로컬의 `chunks.jsonl`에서 별도로 생성·업로드합니다. 재색인 완료 시 전용 테이블에서 축소본에 포함되지 않은 이전 청크를 제거합니다.

Git에는 `.env.example`만 포함합니다. `.env`, API 키, 원본 ZIP, 처리 인덱스, 호출별 JSON 결과, holdout 골드는 `.gitignore`에서 제외합니다.

## 평가

```powershell
uv run pytest -q
uv run python eval/run_eval.py --split dev --repeat 3 --system all --exclude-ids ED05 ED06
```

평가기는 `llm_only`, `rag`, `rag_filter`를 같은 출력 스키마로 비교합니다. 결과는 `eval/results/`에 저장합니다. 위 명령은 3개 시스템을 각 3회 실행하며 Upstage API 요금이 발생합니다. `ED05`·`ED06`은 판정 기준 검토가 끝나지 않아 이 dev 점수에서만 제외합니다. `holdout`은 `--final` 없이는 실행할 수 없고 프롬프트·검색 튜닝에 쓰지 않습니다. `llm_only`는 근거가 없으므로 사실 주장을 `insufficient`로 내리는 안전장치가 그대로 적용됩니다.

로컬의 전체 dev·holdout 초안은 `eval/gold/gold_draft.jsonl`입니다. 공개 저장소에는 dev 33건만 담은 [`gold_public_dev.jsonl`](eval/gold/gold_public_dev.jsonl)을 올리고 holdout과 과거 범위 골드는 제외합니다. 판정 분포와 검토 상태는 [골든셋 안내](eval/gold/README.md)를 참고하세요.

이전 `gpt-5.4-mini` 기준선(후일 반대 근거 검색 추가 전)의 3회 Macro-F1은 dev에서 `llm_only` 0.368, `rag` 0.466±0.019, `rag_filter` 0.578±0.048이고, holdout에서 각각 0.204, 0.488±0.023, 0.551±0.062였습니다. [dev 기준선](eval/results/summary_dev_baseline.md)과 [holdout 기준선](eval/results/summary_holdout_baseline.md)에 보관합니다.

Upstage `solar-pro-4`의 [dev 비교 평가 요약](eval/results/summary_dev.md)은 ED05·ED06 제외 31건, 시스템별 3회 실행 결과입니다. 이 점수는 ED01 사용자 검토·수정 **전** 데이터 기준입니다. Macro-F1은 `llm_only` `0.374 ± 0.012`, `rag` `0.888 ± 0.022`, `rag_filter` `0.918 ± 0.040`입니다. `rag_filter`의 시대착오 precision/recall은 `0.917 ± 0.118`/`0.867 ± 0.189`, 기본 Evidence Recall@5는 `0.807 ± 0.025`입니다. `rag`보다 필터 RAG가 이 dev 표본에서 높았지만, 반복 간 편차와 초안 골드의 검토 상태를 고려해 일반 성능 향상으로 단정하지 않습니다. 전체 호출 결과 JSON은 근거 발췌가 포함될 수 있어 로컬 `eval/results/`에만 보관하고 Git에는 올리지 않습니다.

ED01은 사용자 검토에 따라 부산 경유를 단정하지 않는 문장으로 고쳤고, 범위 밖인 1905년 개시 사실은 현재 gold에 넣지 않았습니다. 수정 후 ED01 단건 추적은 `possible`이었습니다. 이 변경을 포함한 세 시스템 반복 평가는 아직 다시 실행하지 않았습니다.

이 결과는 역사학적 검토를 마친 골드셋 점수가 아닙니다. 기존 holdout 점수 `0.344`는 이전 동결 버전에서 얻은 9건 단회 결과로, 현재 코드 성능으로 간주하거나 개선 검증에 재사용하지 않습니다. 새 holdout 평가는 설정과 골드를 고정한 뒤 최종 평가로만 수행합니다. 세부 오류와 반복 간 변동은 [조건부 판정과 변동 진단](eval/results/diagnosis_conditional_variance.md)에 기록했습니다.

1차 마무리로 dev 골드 5건과 신규 시놉시스 5건을 각 1회 확인했습니다. 실행 결과와 비용은 [최종 시놉시스 점검](eval/results/final_acceptance_2026-12-19.md)에 기록했습니다. 최종 코드와 공개 dev 전용 평가 데이터에 대해 전체 테스트 87개가 통과했습니다. 원문 인용이 포함된 상세 실행 JSON은 로컬에서만 보관합니다.

Upstage의 G06·G28 오류와 [근거 분류·인용 수정 후 검증](eval/results/diagnosis_upstage_after_span.md)을 기록했습니다. 진단을 다시 실행하는 `eval/trace_dev.py --ids ...`는 지정한 dev 사례마다 실제 Upstage API를 호출합니다.

## 주말 과제: 도구 연결

- 붙인 기능: 시놉시스 고증 점검에서 사용자가 자료 범위 포함 여부를 묻는 경우, 모델이 기간 확인 도구 호출 여부를 고릅니다.
- 도구 이름: `check_period_scope`
- 도구 설명(docstring): “입력된 연도·월이 현재 고증 자료의 수록 기간 안인지 확인한다.”

| **번호** | **넣은 입력(요약)** | **부른 도구** | **도구 결과** | **직접 센 값이나 원문** | **막힌 곳** |
| :----- | :---------------- | :----------- | :----------- | :---------------- | :------- |
| 1 | 1945년 9월 배경이 자료 범위 안인지 확인해 달라는 요청 | `check_period_scope` | 범위 밖: 1945-09은 1910-08~1945-08과 겹치지 않음 | 설정: 1945-09 | 없음 |
| 2 | 1910년 배경이 자료 범위에 포함되는지 확인해 달라는 요청 | `check_period_scope` | 일부만 범위 안: 1910년 중 1910-08~1910-12만 포함 | 설정: 1910 | 없음 |
| 3 | 1923년 형평사 설립 배경을 고증해 달라는 요청 | 없음 | - | - | 없음 |

### 핵심 개념

- 답: 모델은 요청 내용을 보고 기간 확인이 필요한지와 확인할 날짜를 정합니다. 내 코드는 [`src/period_tool.py:50`](src/period_tool.py#L50)에서 모델 응답에 따라 [`check_period_scope()`](src/period_tool.py#L27)를 실행합니다. [`src/api.py:46`](src/api.py#L46)에서 도구 결과를 그래프에 넣고, [`src/graph.py:122`](src/graph.py#L122)가 claim 추출 프롬프트에 전달해 모델이 참고합니다. [`app.py:148`](app.py#L148) 아래에서 답 뒤에 도구 이름과 반환값을 보여줍니다.

코드 위치: [`src/period_tool.py`](src/period_tool.py), [`src/api.py`](src/api.py), [`src/graph.py`](src/graph.py), [`app.py`](app.py).

도구 호출 화면: [공개 앱](https://gojeung-check.streamlit.app/)에서 실행했습니다.

![공개 앱의 도구 호출과 결과](images/tool-call-public.png)

## RAG 적용

- 적재한 문서: 카이로선언문(1943년 11월 27일) 발췌, `data/rag/cairo_declaration_excerpt.txt`. 출처와 이용 표시는 [`data/rag/SOURCE.md`](data/rag/SOURCE.md)에 기록했습니다.
- 청크 개수: 빈 줄 기준 문단 3개. 자료 질문은 Supabase `gojeung_assignment_chunks_v2`, 고증 점검은 별도 `gojeung_history_chunks_v1` 테이블을 사용합니다.
- 답이 있는 질문 1: `카이로선언은 조선의 독립에 대해 어떤 결의를 밝혔나요?`
- 답이 있는 질문 2: `카이로선언문은 언제 발표됐나요?`
- 답이 없는 질문: `카이로선언에서 독립 후 첫 대한민국 대통령을 정했나요?`
- 실행 화면:

![답이 있는 질문 1](images/rag-q1.png)
![답이 있는 질문 2](images/rag-q2.png)
![답이 없는 질문](images/rag-q3.png)

- 막힌 곳: 자료 질문은 로컬 Supabase 적재와 세 질문 검증을 마쳤습니다. 공개 배포에서는 Streamlit Secrets에 `SUPABASE_DB_URL`과 `UPSTAGE_API_KEY`를 둡니다. 고증 자료 테이블은 로컬 청크 적재가 별도로 필요합니다. 값은 GitHub에 올리지 않습니다.

## 안전 규칙

- 근거가 없거나 인용문이 원문과 일치하지 않으면 시대착오로 판정하지 않습니다.
- 시대착오에는 반대 근거를 요구하며 상충 근거도 함께 보여 줍니다.
- 타임슬립 같은 허구 설정은 사실 판정에서 제외합니다.
- 현재 자료에 없는 구체적 생활상은 근거 부족으로 남깁니다.

## 문서

- [AGENTS.md](AGENTS.md): 작업 규칙과 판정 안전장치
- [docs/SPEC.md](docs/SPEC.md): 범위, 스키마, 파이프라인, 완료 기준
- [docs/PROMPTS.md](docs/PROMPTS.md): P0~P8 단계별 작업 지시
- [docs/SOURCE_SELECTION.md](docs/SOURCE_SELECTION.md): 자료 선택과 범위
- [docs/SOURCE_NEXT_BATCH.md](docs/SOURCE_NEXT_BATCH.md): 새 자료 확보 우선 목록 및 이용 방식
- [eval/gold/README.md](eval/gold/README.md): 골든셋 구성과 검증 상태
