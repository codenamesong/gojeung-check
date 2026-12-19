# 평가 요약 (dev, 반복 1회)

LLM: `gpt-6-luna` · 임베딩: `intfloat/multilingual-e5-small` · top-k: 8

| 시스템 | 검증된 주장 | Macro-F1 (6종) | Macro-F1 (관측 라벨) | 시대착오 정밀도 | 시대착오 재현율 | FPR | Evidence Recall@5 | Unsupported Claim Rate | Clarification Accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| llm_only | 21 | 0.368 | 0.368 | — | 0.000 | 0.000 | 0.000 | — | 1.000 |
| rag | 21 | 0.545 | 0.545 | 1.000 | 0.667 | 0.000 | 0.533 | 0.000 | 1.000 |
| rag_filter | 21 | 0.699 | 0.699 | 1.000 | 1.000 | 0.000 | 0.733 | 0.000 | 1.000 |
