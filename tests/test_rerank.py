import dataclasses
from pathlib import Path

import pytest

from app import rerank as rerank_module
from app.rerank import (
    DOWNLOAD_FILES,
    MODEL_FILE,
    MODEL_SHA256,
    TOKENIZER_FILE,
    OnnxScorer,
    download_model,
    file_sha256,
    load_reranker,
    main,
    rerank,
)
from app.search import Hit


def hit(ident: str, text: str = "text", distance: float = 0.3) -> Hit:
    return Hit(ident, text, "Book", 1, "1", False, False, distance)


def test_rerank_orders_by_score_and_attaches_the_scores() -> None:
    hits = [hit("a", "one"), hit("b", "two"), hit("c", "three")]
    scores = {"one": 1.0, "two": 3.0, "three": 2.0}
    result = rerank(lambda q, texts: [scores[t] for t in texts], "question", hits)
    assert [h.id for h in result] == ["b", "c", "a"]
    assert [h.score for h in result] == [3.0, 2.0, 1.0]
    assert [h.score for h in hits] == [None, None, None]  # the input is not changed


def test_equal_scores_keep_the_cosine_order() -> None:
    hits = [hit("a"), hit("b"), hit("c")]
    assert [h.id for h in rerank(lambda q, texts: [1.0] * len(texts), "q", hits)] == ["a", "b", "c"]


def test_rerank_passes_the_question_and_every_text_to_the_scorer() -> None:
    seen = []

    def scorer(question, texts):
        seen.append((question, list(texts)))
        return [0.0] * len(texts)

    rerank(scorer, "what is it?", [hit("a", "x"), hit("b", "y")])
    assert seen == [("what is it?", ["x", "y"])]


def test_rerank_rejects_a_scorer_that_returns_the_wrong_number_of_scores() -> None:
    with pytest.raises(ValueError, match="1 scores for 2 chunks"):
        rerank(lambda q, texts: [1.0], "q", [hit("a"), hit("b")])


def test_rerank_of_nothing_is_nothing() -> None:
    assert rerank(lambda q, texts: [], "q", []) == []


# --- the ONNX scorer, with a fake session and tokenizer ------------------------------------


class FakeInput:
    def __init__(self, name: str) -> None:
        self.name = name


class FakeEncoding:
    def __init__(self, n: int) -> None:
        self.ids = [1, n, 2]
        self.attention_mask = [1, 1, 1]
        self.type_ids = [0, 0, 1]


class FakeTokenizer:
    def encode_batch(self, pairs):
        return [FakeEncoding(len(text)) for _, text in pairs]


class FakeSession:
    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        self.feeds: list[dict] = []

    def get_inputs(self):
        return [FakeInput(n) for n in self.names]

    def run(self, outputs, feed):
        import numpy as np

        self.feeds.append(feed)
        return [np.array([[float(row[1])] for row in feed["input_ids"]])]


def test_the_onnx_scorer_feeds_the_model_and_returns_one_float_per_text() -> None:
    session = FakeSession(("input_ids", "attention_mask", "token_type_ids"))
    scorer = OnnxScorer(session, FakeTokenizer())
    assert scorer("q", ["ab", "abcde"]) == [2.0, 5.0]
    assert set(session.feeds[0]) == {"input_ids", "attention_mask", "token_type_ids"}
    assert session.feeds[0]["input_ids"].shape == (2, 3)


def test_the_onnx_scorer_skips_token_types_when_the_model_does_not_take_them() -> None:
    session = FakeSession(("input_ids", "attention_mask"))
    OnnxScorer(session, FakeTokenizer())("q", ["ab"])
    assert set(session.feeds[0]) == {"input_ids", "attention_mask"}


def test_the_onnx_scorer_with_no_texts_does_not_run_the_model() -> None:
    session = FakeSession(("input_ids", "attention_mask"))
    assert OnnxScorer(session, FakeTokenizer())("q", []) == []
    assert session.feeds == []


# --- loading ------------------------------------------------------------------------------


def test_file_sha256_matches_hashlib(tmp_path: Path) -> None:
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    assert file_sha256(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_no_reranker_when_it_is_switched_off(settings, tmp_path, capsys) -> None:
    off = dataclasses.replace(settings, rerank=False, rerank_model_dir=tmp_path)
    assert load_reranker(off) is None
    assert capsys.readouterr().err == ""


def test_no_reranker_and_a_hint_when_the_model_is_not_downloaded(
    settings, tmp_path, capsys
) -> None:
    missing = dataclasses.replace(settings, rerank_model_dir=tmp_path / "none")
    assert load_reranker(missing) is None
    assert "python -m app.rerank --download" in capsys.readouterr().err


def test_no_reranker_when_the_model_file_is_not_the_expected_one(
    settings, tmp_path, capsys
) -> None:
    (tmp_path / "onnx").mkdir()
    (tmp_path / MODEL_FILE).write_bytes(b"not the model")
    (tmp_path / TOKENIZER_FILE).write_text("{}")
    cfg = dataclasses.replace(settings, rerank_model_dir=tmp_path)
    assert load_reranker(cfg) is None
    assert "not the expected one" in capsys.readouterr().err


def test_the_settings_default_to_a_git_ignored_model_folder(settings) -> None:
    assert settings.rerank is True
    assert settings.rerank_model_dir.parts[-3:-1] == ("data", "models")


# --- download -----------------------------------------------------------------------------


def test_download_fetches_every_file_and_keeps_a_model_with_the_right_hash(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(rerank_module, "MODEL_SHA256", file_sha256_of(b"model bytes"))
    asked = []

    def fetch(repo_id, filename, local_dir):
        asked.append(filename)
        target = Path(local_dir) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"model bytes")
        return str(target)

    path = download_model(tmp_path, fetch)
    assert path == tmp_path / MODEL_FILE and path.exists()
    assert tuple(asked) == DOWNLOAD_FILES


def test_download_removes_a_model_with_the_wrong_hash(tmp_path) -> None:
    def fetch(repo_id, filename, local_dir):
        target = Path(local_dir) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"something else")
        return str(target)

    with pytest.raises(ValueError, match="SHA-256"):
        download_model(tmp_path, fetch)
    assert not (tmp_path / MODEL_FILE).exists()


def file_sha256_of(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def test_the_expected_hash_is_a_sha256_hex_string() -> None:
    assert len(MODEL_SHA256) == 64 and set(MODEL_SHA256) <= set("0123456789abcdef")


# --- the command line ---------------------------------------------------------------------


def _settings():
    from app.config import load_settings

    return load_settings({})


def test_main_without_download_reports_when_the_model_is_missing(
    monkeypatch, tmp_path, capsys
) -> None:
    cfg = dataclasses.replace(_settings(), rerank_model_dir=tmp_path)
    monkeypatch.setattr(rerank_module, "load_settings", lambda: cfg)
    assert main([]) == 1
    assert "re-ranker not available" in capsys.readouterr().out


def test_main_download_reports_success_and_failure(monkeypatch, tmp_path, capsys) -> None:
    cfg = dataclasses.replace(_settings(), rerank_model_dir=tmp_path)
    monkeypatch.setattr(rerank_module, "load_settings", lambda: cfg)
    monkeypatch.setattr(rerank_module, "download_model", lambda model_dir: model_dir / MODEL_FILE)
    assert main(["--download"]) == 0
    assert "downloaded and verified" in capsys.readouterr().out

    def fail(model_dir):
        raise ValueError("no good")

    monkeypatch.setattr(rerank_module, "download_model", fail)
    assert main(["--download"]) == 1
    assert "download failed: no good" in capsys.readouterr().out


# --- a broken model file must never stop the API from starting ---------------------------------


def _model_dir(tmp_path, monkeypatch):
    (tmp_path / "onnx").mkdir()
    (tmp_path / MODEL_FILE).write_bytes(b"fake model")
    (tmp_path / TOKENIZER_FILE).write_text("not a tokenizer")
    monkeypatch.setattr(rerank_module, "MODEL_SHA256", file_sha256_of(b"fake model"))
    return tmp_path


def test_a_corrupt_tokenizer_means_no_reranker_not_a_crash(settings, tmp_path, monkeypatch, capsys):
    cfg = dataclasses.replace(settings, rerank_model_dir=_model_dir(tmp_path, monkeypatch))
    assert load_reranker(cfg) is None
    assert "could not be loaded" in capsys.readouterr().err


def test_a_model_session_that_cannot_start_means_no_reranker(
    settings, tmp_path, monkeypatch, capsys
):
    cfg = dataclasses.replace(settings, rerank_model_dir=_model_dir(tmp_path, monkeypatch))

    class Tok:
        def enable_truncation(self, **kwargs):
            pass

        def enable_padding(self, **kwargs):
            pass

    monkeypatch.setattr(rerank_module.Tokenizer, "from_file", staticmethod(lambda path: Tok()))

    def broken(*args, **kwargs):
        raise RuntimeError("unsupported model")

    monkeypatch.setattr(rerank_module.onnxruntime, "InferenceSession", broken)
    assert load_reranker(cfg) is None
    assert "could not be loaded" in capsys.readouterr().err


def test_the_scorer_reads_the_label_and_the_text_and_the_hit_keeps_its_text() -> None:
    labelled = Hit("a", "Treatment is rest.", "Book", 1, "1", False, False, 0.3, context="Gout: ")
    seen: list[str] = []

    def scorer(question: str, texts) -> list[float]:
        seen.extend(texts)
        return [1.0]

    (result,) = rerank(scorer, "q", [labelled])
    assert seen == ["Gout: Treatment is rest."]
    assert result.text == "Treatment is rest." and result.context == "Gout: "
