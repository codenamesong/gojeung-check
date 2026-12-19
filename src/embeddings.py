"""검색 인덱스용 로컬 E5 임베딩 공급자."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

LOCAL_MODEL_ID = "intfloat/multilingual-e5-small"
LOCAL_MODEL_DIR = Path(__file__).resolve().parents[1] / "data/processed/models/multilingual-e5-small"


class LocalE5Embeddings:
    """로컬 multilingual-e5-small ONNX로 passage/query 임베딩을 생성한다."""

    def __init__(self, model_dir: Path = LOCAL_MODEL_DIR, model_file: str = "model.onnx") -> None:
        model_path = model_dir / "onnx" / model_file
        tokenizer_path = model_dir / "tokenizer.json"
        if not model_path.is_file() or not tokenizer_path.is_file():
            raise FileNotFoundError(f"로컬 임베딩 모델 파일이 없습니다: {model_dir}")
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        self.session = ort.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path)).compile()
        self.pad_id = self.tokenizer.token_to_id("<pad>") or 1
        self.eos_id = self.tokenizer.token_to_id("</s>") or 2

    def _encode(self, texts: list[str], prefix: str) -> list[list[float]]:
        if not texts:
            return []
        encodings = self.tokenizer.encode_batch([f"{prefix}: {text}" for text in texts])
        sequences = []
        for encoding in encodings:
            ids = encoding.ids
            if len(ids) > 512:
                ids = ids[:511] + [self.eos_id]
            sequences.append(ids)
        max_length = max(len(ids) for ids in sequences)
        input_ids = np.full((len(sequences), max_length), self.pad_id, dtype=np.int64)
        attention_mask = np.zeros_like(input_ids)
        for index, ids in enumerate(sequences):
            input_ids[index, : len(ids)] = ids
            attention_mask[index, : len(ids)] = 1
        states = self.session.run(
            ["last_hidden_state"],
            {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "token_type_ids": np.zeros_like(input_ids),
            },
        )[0]
        pooled = (states * attention_mask[:, :, None]).sum(axis=1)
        pooled /= attention_mask.sum(axis=1)[:, None]
        pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
        return pooled.tolist()

    def __call__(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, "passage")

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, "query")
