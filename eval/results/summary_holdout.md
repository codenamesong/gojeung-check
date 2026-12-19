# 평가 요약 (holdout, 반복 1회)

LLM: `solar-pro-4` · 임베딩: `intfloat/multilingual-e5-small` · top-k: 8

| 시스템 | 검증된 주장 | Macro-F1 (6종) | Macro-F1 (관측 라벨) | 시대착오 정밀도 | 시대착오 재현율 | FPR | 기본 검색 Evidence Recall@5 | 실제 파이프라인 청크 재현율 | 실제 파이프라인 문서 재현율 | Unsupported Claim Rate | Clarification Accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rag_filter | 9 | 0.344 | 0.413 | 1.000 | 1.000 | 0.000 | 0.857 | 0.857 | 0.857 | 0.000 | — |
