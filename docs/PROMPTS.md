> 참고: 이 파일의 P0~P8 프롬프트는 이전 시놉시스 고증 파이프라인 작업 기록입니다. 현재 앱의 제품 범위는 `docs/SPEC.md`의 일제강점기 한국사 학습 도우미입니다.

# Codex 단계별 프롬프트

현재 프로토타입 시기는 **1910년 8월~1945년 8월**입니다. 아래의 1910년 사례는 월을 확인해야 범위 내인지 알 수 있는 테스트 예시입니다. 범위와 자료 선별 기준은 `docs/SPEC.md`를 따릅니다.

사용법
- Codex에 프로젝트 폴더를 열면 `AGENTS.md`가 자동 지침으로 쓰입니다. 각 프롬프트는 **한 번에 하나씩** 붙여 넣으세요.
- 앞 단계의 테스트가 통과한 뒤에 다음 단계로 갑니다.
- 모든 프롬프트 공통 머리말(생략 가능, AGENTS.md가 읽히지 않을 때만):
  > `AGENTS.md`와 `docs/SPEC.md`를 먼저 읽고 따르세요. 아래 단계 범위 밖은 건드리지 마세요.

---

## P0. 프로젝트 골격
```
AGENTS.md와 docs/SPEC.md를 읽고 프로젝트 골격을 만들어 주세요.

할 일
- uv로 pyproject.toml 구성 (Python 3.11+). 의존성: langgraph, pydantic, chromadb, rank_bm25, streamlit, pytest, python-dotenv. LLM/임베딩 SDK는 아직 넣지 말고 이유를 알려 주세요.
- src/config.py: 모델명, top_k, 경로, 시드를 .env에서 읽는 설정.
- src/schemas.py: SPEC 3장의 CheckResult, Claim, Evidence, Period와 Chunk(6장)를 Pydantic으로 정의.
- src/llm.py: LLM 호출 추상화 인터페이스만(구현은 NotImplemented, 구조화 출력 메서드 시그니처 포함).
- .env.example, tests/test_schemas.py (예시 JSON이 스키마를 통과하는지).

완료 조건: uv run pytest 통과. 다른 기능은 만들지 마세요.
```

## P1. 데이터 로더와 청킹
```
data/raw/ 아래 파일을 읽어 data/processed/chunks.jsonl을 만드는 파이프라인을 작성해 주세요. 크롤링 코드는 쓰지 마세요.

입력 형식 가정(data/raw/*.jsonl): {"title","text","url","source_type","license","event_date_start","event_date_end","valid_from","valid_to","topic"} 중 일부만 있을 수 있음.

할 일
- src/ingest.py: 로더 + 청킹(헤딩 우선, 약 500~800자, 문단 경계, 약간의 겹침) + 메타데이터 보존.
- 청크에 chunk_id, doc_id 부여(결정적). 청크 텍스트 앞에 제목을 붙인 embed_text 필드도 생성.
- 날짜 필드는 YYYY, YYYY-MM, YYYY-MM-DD만 허용하고, 잘못된 값은 null로 두고 경고 로그.
- 샘플 입력 3개를 tests/fixtures/에 만들고 tests/test_ingest.py 작성(청크 길이, ID 결정성, 메타 보존).

완료 조건: pytest 통과. 실제 데이터는 제가 data/raw/에 직접 넣습니다.
```

## P2. Supabase 하이브리드 검색
```
src/supabase_history.py를 작성하고 Streamlit 고증 점검에서 사용해 주세요 (SPEC 7장).

- Upstage 임베딩과 Supabase PGVectorStore를 사용합니다. 기존 과제 자료 테이블과 분리된 `gojeung_history_chunks_v1` 테이블에 적재합니다.
- `scripts/create_supabase_subset.py`는 연도·주제별 비율을 유지해 약 10,000개 청크를 결정적으로 선택하고 모든 당대 기록과 문서별 청크 묶음을 보존합니다. Gold/holdout은 표본 선정에 읽지 않습니다.
- `scripts/build_supabase_history_index.py`가 축소본을 배치 적재하고 결정적 ID로 재실행 시 중복을 막으며, 적재 뒤 축소본에 없는 이전 행을 전용 테이블에서 제거합니다.
- `search(query, period=None, top_k=8)`: Supabase 전문 검색 + 벡터 검색을 RRF(k=60)로 결합하고 시기 필터를 적용.
- 시기 필터: claim 기간과 청크의 event_date 또는 valid 범위가 겹치면 통과, 날짜가 모두 null이면 통과(단 결과에 date_unknown=True 표시).
- 검색 모듈 테스트에서는 가짜 저장소를 주입해 외부 API 호출 없이 기간 필터와 검색 결과 변환을 확인합니다.

테스트(tests/test_supabase_history.py)
- 같은 사실의 연도만 다른 두 청크로 시기 필터가 결과를 바꾸는지
- 날짜 null 청크 처리
- RRF 순서

완료 조건: pytest 통과.
```

## P3. claim 추출과 시기 확정
```
src/nodes/extract.py와 src/nodes/period.py를 작성해 주세요 (SPEC 5장 1~2번).

- extract_claims(synopsis) -> list[Claim 초안] : LLM 구조화 출력으로 claim, category, 허구 설정 여부(fictional_exempt), 가정(assumptions)을 추출. 추정과 사실을 분리.
- resolve_period(synopsis, claims, period_hint) -> Period + needs_clarification : 정밀도(year/month/unknown) 판단. 판정에 영향을 주는 모호성(예: 1910년 8월 전후)만 질문으로 만들고, 영향 없는 모호성은 conditions용 가정으로 남김.
- 프롬프트 문자열은 src/prompts/ 아래 별도 파일로 분리.
- LLM은 src/llm.py 인터페이스를 쓰고, 테스트는 가짜 LLM 응답(fixtures)으로.

테스트: 노비 시놉시스(gold G30)에서 claim 3개(노비 신분, 연애, 타임슬립)와 exempt 분리, "1910년" 월 미지정이면 질문 생성.
gold 파일의 expected_verdict나 rationale_draft를 프롬프트에 넣지 마세요.
```

## P4. 근거 평가와 판정
```
src/nodes/grade.py, src/nodes/judge.py, src/guardrails.py를 작성해 주세요 (SPEC 5장 4~6번, AGENTS.md 절대 규칙).

- grade_evidence: 청크마다 supports|contradicts|context|irrelevant 분류, irrelevant 제거.
- judge: 남은 근거로 verdict, reason, conditions, limitations, alternatives 생성. 대체안(alternatives)은 근거 chunk_id가 없으면 출력하지 않음.
- guardrails.verify(claim_result, chunks): 규칙 1~5를 코드로 강제
  1) 근거 0건이면 anachronism 불가 → insufficient
  2) quote가 청크 원문(공백 정규화)에 없으면 해당 근거 제거
  3) anachronism인데 contradicts 근거가 없으면 insufficient 또는 conditional로 하향
  4) 상충 근거 유지
  5) exempt는 사실 판정 금지

테스트(tests/test_guardrails.py): 규칙 하나당 최소 1개 케이스. 가짜 LLM이 일부러 거짓 인용을 반환해도 제거되는지.
```

## P5. 그래프 조립과 check()
```
src/graph.py에 LangGraph로 파이프라인을 조립하고, src/api.py에 check(synopsis, period_hint=None) -> CheckResult를 만들어 주세요.

- 노드 순서와 분기는 SPEC 5장 도식을 따름. 시기 모호성이 판정에 영향을 주면 해당 claim은 clarify로 처리하고 나머지는 진행.
- 노드별 입출력 요약을 logs/*.jsonl에 기록(비밀 값 제외).
- LLM 파싱 실패 시 1회 재시도, 실패하면 insufficient로 안전 처리.
- scripts/run_check.py "시놉시스" 로 CLI 실행 가능하게.

테스트: 가짜 LLM + 작은 가짜 인덱스로 end-to-end가 스키마를 만족하는 CheckResult를 반환.
```

## P6. 평가 하네스
```
eval/run_eval.py를 작성해 주세요 (SPEC 8장).

- eval/gold/gold_draft.jsonl(없으면 gold.jsonl)을 읽고, --split dev|holdout|all 지원. holdout은 --final 플래그 없이는 실행 거부.
- 골드 데이터는 시놉시스 레코드의 `claims` 배열을 claim 단위로 평가한다. `fact_group`이 다른 split에 걸쳐 있으면 오류 처리하고, `adjudication_status != "verified"` 또는 `expected_verdict == null`인 claim은 점수 집계에서 제외한다.
- 시스템 3종: llm_only(검색 없이 같은 스키마로 판정), rag(시기 필터 off), rag_filter.
- 지표: 판정 Macro-F1, 시대착오 Precision/Recall, False Positive Rate, Evidence Recall@5(gold에 근거 청크 ID가 있는 항목만), Unsupported Claim Rate, Clarification Accuracy. 모든 지표는 원자적 claim 단위로 계산.
- --repeat N 지원, 결과를 eval/results/{timestamp}_{system}.json 과 summary.md 로 저장.
- 지표 계산 함수는 순수 함수로 분리하고 tests/test_metrics.py로 작은 손계산 예시를 검증.

주의: gold 내용을 시스템 프롬프트에 넣지 마세요.
```

## P7. Streamlit UI
```
app.py를 Streamlit으로 작성해 주세요 (SPEC 9장). UI는 check()가 돌려주는 JSON만 사용하고 로직을 넣지 마세요.

- 입력창, 시기 힌트(선택), 실행 버튼, 로딩 표시.
- 상단 요약(판정별 개수), 항목별 카드(판정 배지 색상, 이유, 조건/한계, 근거 인용+링크+자료 유형, 대체안), 되묻기 영역, exempt는 회색.
  - 예시 입력 버튼 3개: ①1910년 8월 타임슬립 노비 시놉시스 ②1945년 8월의 날짜 모호성(되묻기 예) ③근거가 없을 법한 생활사 질문(근거 부족 예).
- 근거가 없는 항목에 "근거 없음"을 명확히 표시.

완료 조건: streamlit run app.py가 에러 없이 뜨고, 가짜 LLM 모드(환경변수)로도 화면이 확인 가능.
```

## P8. 회귀와 정리 (선택)
```
지금까지의 코드를 점검해 주세요.
- AGENTS.md 절대 규칙 6개가 코드와 테스트로 모두 보장되는지 표로 정리
- 사용되지 않는 코드, 중복, 프롬프트에 gold 정보가 새어 들어간 곳이 있는지 확인
- README의 TODO 중 완료된 항목에 [x] 표시
수정은 하지 말고 발견 사항만 보고해 주세요.
```

---

## 사람이 직접 할 일 (Codex에 맡기지 않기)
- `data/raw/`에 자료 넣기, 약관/라이선스 확인
- gold의 근거 확인과 `verified: true` 처리, `gold.jsonl` 승격
- 모델/임베딩 공급자 선택과 `.env` 작성 (키를 대화에 붙여 넣지 말 것)
- holdout 최종 평가는 설정이 고정된 뒤 1회
