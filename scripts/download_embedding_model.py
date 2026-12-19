"""공개 multilingual-e5-small ONNX 모델 파일만 로컬에 내려받는다."""

from __future__ import annotations

from pathlib import Path

from huggingface_hub import snapshot_download


ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data" / "processed" / "models" / "multilingual-e5-small"


def main() -> None:
    snapshot_download(
        repo_id="intfloat/multilingual-e5-small",
        revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
        allow_patterns=["onnx/model.onnx", "tokenizer.json"],
        local_dir=TARGET,
    )
    print(f"model saved: {TARGET}")


if __name__ == "__main__":
    main()
