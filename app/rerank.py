"""The local re-ranker: a small cross-encoder that reads the question and a chunk together.

The cosine search finds candidates quickly but cannot compare a question with a chunk closely.
The cross-encoder can: it gives each (question, chunk) pair a score, and the best score picks the
chunk and decides "I don't know". It runs on this machine with onnxruntime. The model file is
downloaded once with `python -m app.rerank --download`; without it the app falls back to Step A
(cosine distance only) and says so in the trace. The model never writes text: it only scores.
"""

import argparse
import dataclasses
import hashlib
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import onnxruntime
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

from app.config import Settings, load_settings
from app.search import Hit

MODEL_REPO = (
    "Xenova/ms-marco-MiniLM-L-6-v2"  # an ONNX conversion of cross-encoder/ms-marco-MiniLM-L-6-v2
)
MODEL_FILE = "onnx/model.onnx"
MODEL_SHA256 = "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870"
TOKENIZER_FILE = "tokenizer.json"
DOWNLOAD_FILES = (MODEL_FILE, TOKENIZER_FILE, "config.json", "tokenizer_config.json")
MAX_TOKENS = 512  # the model's limit for the question and the chunk together
HASH_READ_BYTES = 1024 * 1024

Scorer = Callable[[str, Sequence[str]], list[float]]
"""Takes a question and chunk texts; returns one score per text (higher is a better match)."""


class OnnxScorer:
    """Scores (question, text) pairs with the downloaded cross-encoder."""

    def __init__(self, session: onnxruntime.InferenceSession, tokenizer: Tokenizer) -> None:
        self.session = session
        self.tokenizer = tokenizer
        self.input_names = {i.name for i in session.get_inputs()}

    def __call__(self, question: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        encoded = self.tokenizer.encode_batch([(question, text) for text in texts])
        feed = {
            "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
        }
        if "token_type_ids" in self.input_names:
            feed["token_type_ids"] = np.array([e.type_ids for e in encoded], dtype=np.int64)
        logits = self.session.run(None, feed)[0]
        return [float(score) for score in logits.reshape(-1)]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while block := handle.read(HASH_READ_BYTES):
            digest.update(block)
    return digest.hexdigest()


def load_reranker(settings: Settings) -> OnnxScorer | None:
    """The scorer, or None when re-ranking is off, the files are missing or the model is not
    the expected file. None means "use Step A"; the reason is printed, never raised."""
    if not settings.rerank:
        return None
    model_path = settings.rerank_model_dir / MODEL_FILE
    tokenizer_path = settings.rerank_model_dir / TOKENIZER_FILE
    if not model_path.exists() or not tokenizer_path.exists():
        print(
            "note: the re-ranker model is not downloaded; using cosine distance only "
            "(Step A). Run: python -m app.rerank --download",
            file=sys.stderr,
        )
        return None
    if file_sha256(model_path) != MODEL_SHA256:
        print(
            "warning: the re-ranker model file is not the expected one; using cosine distance only",
            file=sys.stderr,
        )
        return None
    try:
        tokenizer = Tokenizer.from_file(str(tokenizer_path))
        tokenizer.enable_truncation(max_length=MAX_TOKENS)
        tokenizer.enable_padding()
        session = onnxruntime.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    except Exception:  # noqa: BLE001 - a broken model file must mean Step A, never a dead API
        print(
            "warning: the re-ranker could not be loaded (bad tokenizer or model file); "
            "using cosine distance only",
            file=sys.stderr,
        )
        return None
    return OnnxScorer(session, tokenizer)


def rerank(scorer: Scorer, question: str, hits: Sequence[Hit]) -> list[Hit]:
    """The hits with a score each, best score first. Equal scores keep the cosine order."""
    scores = scorer(question, [hit.search_text for hit in hits])
    if len(scores) != len(hits):
        raise ValueError(f"the scorer gave {len(scores)} scores for {len(hits)} chunks")
    scored = [
        dataclasses.replace(hit, score=score) for hit, score in zip(hits, scores, strict=True)
    ]
    return sorted(scored, key=lambda hit: -(hit.score or 0.0))


def download_model(
    model_dir: Path,
    fetch: Callable[..., str] = hf_hub_download,
) -> Path:
    """Download the model files into `model_dir` and check the model's SHA-256.

    Raises ValueError (and removes the file) when the downloaded model is not the expected one.
    """
    for name in DOWNLOAD_FILES:
        fetch(repo_id=MODEL_REPO, filename=name, local_dir=str(model_dir))
    model_path = model_dir / MODEL_FILE
    if file_sha256(model_path) != MODEL_SHA256:
        model_path.unlink()
        raise ValueError("the downloaded model does not match the expected SHA-256; removed it")
    return model_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage the local re-ranker model.")
    parser.add_argument("--download", action="store_true", help=f"download {MODEL_REPO} (~91 MB)")
    args = parser.parse_args(argv)
    settings = load_settings()
    if not args.download:
        ready = load_reranker(settings) is not None
        print("re-ranker ready" if ready else "re-ranker not available")
        return 0 if ready else 1
    try:
        path = download_model(settings.rerank_model_dir)
    except (OSError, ValueError) as error:
        print(f"download failed: {error}")
        return 1
    print(f"downloaded and verified: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
