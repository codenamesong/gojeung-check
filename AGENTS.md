# AGENTS.md — gojeung-check

근대 한국사(1910년 8월~1945년 8월 프로토타입) 시놉시스 고증 점검 RAG. 상세 명세는 `docs/SPEC.md`, 단계별 작업 지시는 `docs/PROMPTS.md`.

## 작업 규칙
- 작업 전 `docs/SPEC.md`를 읽고, 명세와 충돌하면 임의로 바꾸지 말고 질문하거나 차이를 적어 둔다.
- 한 번에 한 단계(`docs/PROMPTS.md`의 P번호)만 진행한다. 범위 밖 기능을 추가하지 않는다.
- Python 3.11+, 패키지 관리는 `uv`, 테스트는 `pytest`. 타입 힌트 사용.
- 코드 주석과 docstring은 한국어 가능. 식별자는 영어.
- 비밀 값(API 키)은 로컬에서는 `.env`, 배포에서는 Streamlit Secrets로 읽고 코드/로그/커밋에 넣지 않는다. `.env.example`만 커밋한다.
- 네트워크 크롤링 코드를 임의로 작성하지 않는다. 데이터는 사용자가 `data/raw/`에 넣은 파일만 읽는다.
- LLM 호출은 `src/llm.py` 한 곳을 통해서만 한다 (공급자 교체 가능하게).
- 각 단계 끝에 `pytest`가 통과해야 하고, 무엇을 만들었고 무엇을 못 했는지 짧게 보고한다.

## 절대 규칙 (판정 안전장치, 코드로 강제)
1. 근거가 0건이면 `anachronism` 판정 금지 → `insufficient`로 낮춘다.
2. `evidence.quote`는 해당 청크 원문에 실제로 존재해야 한다 (공백 정규화 후 부분 문자열 검사). 없으면 그 근거를 버린다.
3. `anachronism`은 `supports == "contradicts"` 근거가 1건 이상 있어야 한다.
4. 상충 근거(`supports`와 `contradicts` 공존)는 숨기지 않고 결과에 포함한다.
5. 허구 설정(타임슬립 등)은 `exempt`로 분리하고 사실 판정하지 않는다.
6. `holdout` 데이터는 프롬프트/검색 튜닝에 쓰지 않는다. 최종 평가 스크립트에서만 읽는다.

## 폴더
```
data/raw/  data/processed/  eval/gold/  eval/results/  src/  tests/  app.py
```

## 금지
- 정답(gold)을 프롬프트에 직접 넣어 점수를 올리는 행위
- 근거 없이 그럴듯한 설명을 생성하는 fallback
- 요청하지 않은 의존성 대량 추가
