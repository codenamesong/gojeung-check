# SPEC — 근대 한국사 고증 점검 RAG

## 1. 목적
한 줄 시놉시스를 입력하면 검증 가능한 설정(claim)을 추출하고, 시기 메타데이터로 필터링한 근거를 검색해 항목별 판정과 근거 인용, 대체안을 반환한다.

## 2. 범위
- 프로토타입 입력·자료·평가 시기: **1910-08 ~ 1945-08** (양 끝 월 전체 포함). 우리역사넷의 `근대` 분류에는 이 범위 밖 사료도 있으므로 분류명만으로 포함하지 않고 개별 사료의 사건·적용 시기를 확인한다. 자료의 발행일과 서술 대상 시기를 구분한다. 시기를 판정 파이프라인에 하드코딩하지 않는다. 1910년 또는 1945년처럼 경계 연도 안에서 월이 미상인 자료는 범위 내임을 확인할 수 없으면 색인하지 않는다. 날짜 미상인 《신편 한국사》 개요와 1876년 강화도 조약 원문은 `data/raw/reference/`에 보관하고 현재 색인에서 제외한다.
- 제외: 호칭 검증, 말투 변환, 작품 설정집, 다국어, 로그인.

## 3. 입출력

### 입력
```json
{ "synopsis": "string", "period_hint": "optional string (예: '1923-05')" }
```

### 출력 (`check(synopsis) -> CheckResult`) — UI, 평가, 테스트가 모두 이 JSON을 쓴다
```json
{
  "synopsis": "string",
  "period": { "start": "1923-05", "end": "1923-05", "precision": "month" },
  "needs_clarification": [
    { "field": "organization", "question": "어느 단체를 말하나요?", "why_it_matters": "단체별 창립 시기가 다릅니다." }
  ],
  "claims": [
    {
      "claim_id": "C1",
      "text": "진주에서 형평사가 조직되었다",
      "category": "신분제|제도|문물|정치|교육|풍속|경제|군사|사건|생활사|기타",
      "check_type": "fact|plausibility",
      "period": { "start": "1923-05", "end": "1923-05" },
      "verdict": "possible|conditional|anachronism|insufficient|clarify|exempt",
      "reason": "string (근거에 기반한 설명)",
      "conditions": ["string"],
      "limitations": ["string"],
      "evidence": [
        {
          "doc_id": "string", "chunk_id": "string", "title": "string", "url": "string|null",
          "source_type": "encyclopedia|wikipedia|law|newspaper|paper|other",
          "evidence_type": "legal|direct_record|scholarly|personal|retrospective",
          "quote": "string (청크 원문에 실제 존재)",
          "supports": "supports|contradicts|context",
          "event_date": "string|null",
          "license": "string|null", "attribution": "string|null"
        }
      ],
      "alternatives": [ { "text": "다른 단체의 활동으로 바꾸기", "evidence_chunk_ids": ["..."] } ]
    }
  ],
  "summary": { "possible": 0, "conditional": 0, "anachronism": 0, "insufficient": 0, "clarify": 0, "exempt": 0 },
  "overall_assessment": "자료로 뒷받침된 배경과 추가 확인이 필요한 창작 설정을 구분한 요약",
  "out_of_scope": false,
  "assessment_items": [{ "claim_id": "C1", "text": "근거 판정 요약", "evidence_chunk_ids": ["..."] }]
}
```
- `exempt`: 허구 설정(타임슬립 등). 사실 판정하지 않는다.
- `clarify`: 판정에 영향을 주는 정보 부족. `needs_clarification`에도 같은 사유를 넣는다.
- 판정에 영향 없는 모호성은 가정을 `conditions`에 적고 진행한다.
- 시기가 전부 자료 범위 밖이면 모델·색인 초기화 전에 `out_of_scope=true`, 빈 claim 및 질문, 범위 안내를 반환한다. `1930년대`처럼 명시된 연대는 해당 10년 전체로 해석한다.

## 4. 판정 정의
| verdict | 의미 | 필요 조건 |
|---|---|---|
| possible | 설정을 뒷받침 | `supports` 근거 ≥ 1 |
| conditional | 특정 조건에서 가능 | 조건(`conditions`)과 직접 지지 또는 반대 근거 명시 |
| anachronism | 해당 시기와 충돌 | `contradicts` 근거 ≥ 1 |
| insufficient | 판단할 자료 없음 | 검색 결과 없음 또는 근거가 주장을 직접 다루지 않음 |
| clarify | 입력이 모호 | 질문 생성 |
| exempt | 허구 설정 | 검증 제외 |

신뢰도(confidence)는 LLM에게 숫자로 묻지 않는다. 필요하면 근거 개수, 직접성, 상충 여부로 코드가 계산한다.

## 5. 파이프라인 (LangGraph)
```
resolve_period → extract_claims ─(모호)→ ask_clarification(→ END 또는 가정 진행)
                      │
                      ▼
              retrieve (claim별) → grade_evidence → judge → verify_guardrails → compose_report
```
1. **extract_claims**: 시놉시스에서 검증 가능한 역사 설정과 허구 설정 여부를 구조화 출력(JSON schema)으로 추출. 가상 인물의 존재·개인 이력을 사실 주장으로 만들지 않고, 직업·제도·사회관계·행동이 해당 시대·장소에서 가능했는지 검증할 수 있게 표현한다. 직업 등 평가 수식어가 붙은 핵심 설정은 수식어와 검증 대상을 구분한다. 각 claim에 `search_terms`(짧은 핵심어 목록)를 두어 claim 문장과 검색 질의를 분리한다. 법적 지위와 사회 관행처럼 서로 다른 사실은 따로 추출하며, 해석과 추정은 `assumptions`에 분리해 사실로 취급하지 않는다.
2. **resolve_period**: 시기와 정밀도를 확정. 판정에 영향을 주는 모호성이면 `needs_clarification`을 만든다.
   봄·여름·가을은 해당 월 구간으로 해석하고, 연도를 넘는 겨울 표현은 월을 되묻는다.
3. **retrieve**: claim별 하이브리드 검색. Supabase PostgreSQL 전문 검색 + 벡터 검색 → RRF 결합 → 시기 필터. 기본 top-k(8) 후보 안에서 구체적 개념 동의어·한자 표기와 지역이 함께 등장하는 검색, 핵심어 검색, claim 전체 검색의 후보를 결합한다. 기관·제도의 존재·운영 및 변동 질문에는 이전·이후의 관련 개시·폐지 등 기록을 방향별 최대 2개씩 추가한다. 직접 근거가 없으면 추가 검색 후보 최대 4개를 평가하고 동일 개념의 다른 claim 후보 최대 2개를 독립적으로 평가한다. 날짜·지역만 겹치는 위키백과 자료는 검색 결과로 반환하지 않고, 직접 근거가 없을 때 별도 자료에서 최대 2개를 보조 검색한다.
4. **grade_evidence**: 각 청크가 claim을 `supports|contradicts|context|irrelevant` 중 무엇으로 다루는지 판정. 모델은 원문 문장 ID를 고르고 코드는 그 문장을 인용한다. `irrelevant`는 버린다. (관련 문서 ≠ 근거)
5. **judge**: 남은 근거로 verdict, reason, conditions, limitations, alternatives 생성.
6. **verify_guardrails**: 코드로 강제 (AGENTS.md 절대 규칙 1~5). 위반 시 verdict를 낮추거나 근거를 제거. 위키백과 단독 지지·반대는 사실 판정의 확정 근거가 될 수 없으며, 연도만 알려진 기록은 특정 월을 지지할 수 없다. 독립 출처의 상충 관계는 보존한다.
7. **compose_report**: `CheckResult` JSON 조립.

## 6. 데이터

### 문서/청크 스키마 (`data/processed/chunks.jsonl`, 한 줄 = 청크)
```json
{
  "chunk_id": "su-형평사-001",
  "doc_id": "su-형평사",
  "title": "형평사 조직",
  "text": "…",
  "url": "https://…",
  "source_type": "other",
  "evidence_type": "retrospective",
  "event_date_start": "1923-05-13", "event_date_end": "1923-05-13",
  "valid_from": null, "valid_to": null,
  "published_at": null,
  "region": "조선",
  "topic": ["사회"],
  "license": "이용조건 확인 필요"
}
```
- 날짜는 `YYYY`, `YYYY-MM`, `YYYY-MM-DD` 문자열. 모르면 `null`.
- `event_date`(사건 발생), `valid_from/to`(제도 적용), `published_at`(자료 발행)을 섞지 않는다.
- 시기 필터: 기본 검색은 claim 기간과 `[event_date 또는 valid 범위]`가 겹치는 청크를 사용한다. 기관·제도의 존재·운영·변동 질문에는 기간 밖의 관련 변동 기록을 방향별 최대 2개씩 추가한다. 이후의 개시 기록이나 선행 폐지는 동일 대상 및 실제 적용에 대한 원문을 확인한 경우에만 반대 근거로 사용한다. 날짜가 `null`인 청크는 필터를 통과시키되 `evidence_type`과 함께 표시한다.
- 청킹: 제목(헤딩) 단위 우선, 길면 문단 경계로 분할(약 500~800자, 겹침 약간). 청크 앞에 문서 제목을 붙여 임베딩.
- 수집: 일반 웹 크롤링은 하지 않는다. 사용자가 승인한 한국어 위키백과 문서 5건만 공개 Action API로 가져오는 `scripts/import_wikipedia.py`를 사용한다. 위키백과는 `data/raw/reference/wikipedia.jsonl`에 판본 URL·기여자 이력·라이선스와 함께 저장하며 기존 사료 색인과 분리한다. 그 밖의 자료는 사용자가 `data/raw/`에 둔 파일만 읽는다.
- 보조 인물 검색: `한국근현대인물자료` CSV의 경력·학력·직업 항목 중 대상 기간의 연·월·일이 행에 명시된 기록만 `data/processed/people_reference.sqlite3`에 별도 보관한다. 원문 문자열과 개별 인명록 출처를 보존하고 한자 독음은 검색 사본에만 적용한다. 인물의 이름·가족관계·직함만으로 가상 인물의 실재를 단정하지 않으며, 직업·활동의 역사적 가능성을 점검할 후보로만 주 검색 파이프라인에 제공한다. 월이 빠진 경계 연도(1910·1945)는 범위에 들어오는지 확인할 수 없어 제외한다. 제공받은 2026년 파일판의 이용조건은 포털에 현재 표시된 2022년판과 동일한지 확인되지 않았으므로, 해당 파일판 조건을 확인하기 전에는 배포용으로 사용하지 않는다.
- 한국사연대기 파일데이터는 `data/processed/chronicle_local_reference.sqlite3`에서 자료를 찾는 로컬 조사 목록으로만 관리한다. 본문에 1910~1945년 숫자가 언급된 사실은 해당 시기에 사건이 일어났다는 뜻이 아니다. `mentioned_years`는 검색 후보를 찾기 위한 메타데이터이며 사건일로 색인하거나 자동 판정 파이프라인에 넣지 않는다. 원문·해설의 라이선스가 확인되고 개별 사건일을 검토하기 전까지는 사용자가 직접 열람하는 후보 자료다.

## 7. 검색
- 배포 검색은 Upstage `solar-embedding-2-query`/`solar-embedding-2-passage`로 임베딩하고 Supabase pgvector의 전용 `gojeung_history_chunks_v1` 테이블을 사용한다. 다른 과제 자료 테이블과 섞지 않는다. 배포 데이터는 연도·주제별 층화 표본이며 문서별 청크 묶음과 당대 기록을 보존한다.
- Supabase `PGVectorStore`의 하이브리드 검색으로 PostgreSQL 전문 검색과 벡터 검색을 결합하고 RRF(k=60)를 적용한다. 원문 청크와 날짜 메타데이터를 보존해 기간 필터를 검색 결과에 적용한다.
- 오프라인 평가 도구는 로컬 임베딩·Chroma를 계속 사용할 수 있지만 Streamlit 고증 점검 런타임은 로컬 모델 파일에 의존하지 않는다.
- 한자 혼용 원문은 인용용 `text`를 보존한다. 사용자 제공 한국역사용어시소러스의 한글·한자 대응으로 검색 사본을 보강하며, 원문은 덮어쓰지 않는다.
- 리랭커는 1차 범위에서 제외. 검색 범위 확장의 효과를 dev에서 확인한 뒤 필요하면 검토한다.
- 리랭커는 1차 범위에서 제외. 검색 범위 확장의 효과를 dev에서 확인한 뒤 필요하면 검토한다.

## 8. 평가
- 로컬 평가 데이터: `eval/gold/gold_draft.jsonl` (검증 후 `gold.jsonl`로 승격). `split=holdout`은 최종 평가에서만 사용한다. 공개 저장소에는 dev 사례만 합친 `eval/gold/gold_public_dev.jsonl`을 포함하고 holdout 파일은 공개하지 않는다. 공개 복제본의 기본 평가는 dev 전용이며 holdout 실행을 거부한다.
- 골드 JSONL은 시놉시스 레코드 30개를 유지하고, 각 레코드의 `claims` 배열로 원자적 주장을 평가한다. `fact_group`은 같은 역사적 사실을 묻는 사례들을 묶으며, 한 그룹은 `dev`와 `holdout`에 나눠 넣지 않는다.
- 새 dev 검증 사례는 기존 30건 및 holdout을 바꾸지 않고 `eval/gold/dev_extension.jsonl`에 분리 보관한다. dev 평가만 기본 dev split과 이 보강 파일을 합쳐 읽고, holdout 최종 평가는 기존 30건 파일의 holdout만 읽는다. 보강셋은 `validate_dev_extension`으로 구조와 원문 청크 인용을 확인한다.
- 각 claim은 `claim_id`, `text`, `claim_scope`, `category`, `expected_verdict`, `rationale_draft`, `evidence`, `limitations`, `search_hint`, `draft_confidence`, `adjudication_status`를 가진다. 근거 항목은 `source_id`, `source_type`, `claim_relation`, `quote`, `quote_verified`를 기록한다. 원문 확인 전에는 `adjudication_status`를 `verified`로 바꾸지 않는다.
- `expected_verdict`의 허용값은 `possible|conditional|anachronism|insufficient|clarify|exempt`다. `mixed`는 판정 클래스가 아니며, 복합 시놉시스의 각 claim을 따로 채점한다. 아직 합의되지 않은 라벨은 `null`로 두고 검증 평가에서 제외한다.
- 골드 claim의 대상 기간은 프로토타입 범위인 `1910-08`~`1945-08` 안에 둔다. 이전 범위(1894~1910년)에 맞춘 초안은 `eval/gold/legacy/`에 보관하며 현재 범위의 평가에 섞지 않는다. 기본 30개 레코드와 별도 dev 보강셋을 유지하고, 시기·분야 분포를 검토한다. holdout은 최종 평가에서만 사용한다. 골드 검증 스크립트 `python eval/validate_gold.py`로 JSONL 구조, 기간 범위, fact_group split 일관성, 검증 완료 근거를 확인한다.
- 비교군: `llm_only`, `rag`(시기 필터 없음), `rag_filter`(시기 필터 포함). 모델, 파라미터, 스키마 동일.
- 지표:
  - 판정 Macro-F1 (원자적 claim의 verdict 6종 기준; 미검증/미합의 claim 제외)
  - Claim Match Rate: 추출 주장과 골드 claim을 텍스트 유사도로 일대일 대응할 수 있었던 비율. 인물 배경 claim이 먼저 추출되어 역사 사건 claim이 뒤로 밀리는 경우의 위치 기반 채점 오류를 줄인다. 매칭 점수와 대응 결과는 평가 JSON에 기록한다.
  - 보조 지표: 실제 정답이 존재하는 라벨만 평균한 Macro-F1. 작은 holdout에 없는 라벨을 0점으로 넣어 발생하는 점수 상한을 드러내되, 기존 6종 Macro-F1을 대체하지 않는다.
  - 시대착오 Precision / Recall
  - **False Positive Rate**: 정답이 `possible`/`conditional`인데 `anachronism`으로 판정한 비율
  - 기본 검색 Evidence Recall@5: gold 근거 청크가 기간 필터 검색 상위 5개에 포함된 비율. 검색 순위 비교용
  - 실제 파이프라인 청크 재현율: 그래프가 근거 평가에 전달한 전체 청크 중 gold 청크가 포함된 비율
  - 실제 파이프라인 문서 재현율: gold 청크와 같은 원본 문서의 청크가 전달된 비율. 청크 분할 차이로 exact ID가 달라지는 사례를 별도 파악하며 근거의 내용 적합성을 대신하지 않는다.
  - Unsupported Claim Rate: 근거 없는/인용이 원문과 다른 주장의 비율
  - Clarification Accuracy: `clarify` 정답에서 되묻기를 했는지
- 출력: `eval/results/{timestamp}_{system}.json` + 요약 표(마크다운).
- 3회 반복 실행해 변동성을 기록한다 (temperature 설정은 기록).
- `gold`의 `mixed`(복합) 항목은 하위 claim으로 풀어 채점하거나 별도 집계한다.

## 9. UI (Streamlit, `app.py`)
- 입력창 + 시기 힌트(선택) + 실행 버튼.
- 결과: 상단에 개별 claim의 근거 판정으로만 구성한 시놉시스 전체 요약과 판정별 개수, 되묻기 질문을 표시한다. 근거 부족은 불가능 판정이 아님을 알린다. 아래에는 항목별 카드(판정 배지, 이유, 조건/한계, 근거 인용과 링크, 대체안)를 표시한다.
- 개별 설정은 역사 사실(`fact`)과 창작 설정의 개연성(`plausibility`)으로 구분한다. 제작 정보, 인물 수식어와 개인 서사는 검증에서 제외한다. 요약 항목에는 검증된 근거 청크를 연결해 UI에서 바로 원문으로 이동할 수 있게 한다.
- 허구 설정 항목은 회색 "검증 제외".
- UI는 `check()`가 돌려주는 JSON만 사용한다. 비즈니스 로직 금지.

## 10. 기술 스택
Python 3.11+, uv, LangGraph, Pydantic, Supabase pgvector, Streamlit, pytest. LLM 호출은 `src/llm.py`에서 추상화하고, 배포 임베딩은 Upstage API를 사용한다.

## 11. 비기능
- 재현성: 설정(`config.py`)에 모델명, top-k, 시드를 모은다.
- 로깅: 노드별 입력/출력 요약을 `logs/`에 JSONL로 기록(비밀 값 제외).
- 실패 처리: LLM 구조화 출력 파싱 실패 시 1회 재시도 후 `insufficient`로 안전 처리.

## 12. 완료 기준 (프로토타입)
- `check()`가 현재 골드의 평가 대상 dev 사례에서 오류 없이 `CheckResult` 스키마를 반환한다.
- 절대 규칙 6개에 대한 단위 테스트가 통과한다.
- 세 비교군의 지표 표가 생성된다.
- Streamlit에서 예시 3개(1910년 8월 타임슬립 노비, 1945년 8월의 날짜 모호성, 근거 없는 생활사 입력)가 동작한다.
