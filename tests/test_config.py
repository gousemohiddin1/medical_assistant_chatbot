import dataclasses
import hashlib
from pathlib import Path

import pytest

from app.config import (
    EXCLUDED_RANGES,
    SLICE_RANGES,
    Settings,
    cache_path,
    collection_name,
    load_settings,
    page_indexes,
    pdf_sha256,
    settings_hash,
)

PDF_HASH = "a" * 64


def test_defaults_hold_the_spike_values(settings: Settings) -> None:
    assert settings.scope == "slice"
    assert (settings.chunk_min_chars, settings.chunk_max_chars) == (500, 800)
    assert settings.embedder_name == "all-MiniLM-L6-v2"
    assert settings.chroma_batch_size == 500
    assert settings.excluded_ranges == ((1, 62), (3674, 4114))
    assert settings.slice_ranges == SLICE_RANGES
    assert sum(last - first + 1 for first, last in SLICE_RANGES) == 188
    assert settings.doc_name == "Merck Manual 19th ed."
    assert settings.top_k == 5 and settings.cutoff == 0.38  # calibrated in Task 10
    assert settings.question_max_chars == 1000
    assert settings.api_url == "http://127.0.0.1:8001"
    assert settings.debug is False


def test_settings_are_frozen(settings: Settings) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.scope = "full"  # type: ignore[misc]


def test_load_settings_reads_the_environment() -> None:
    result = load_settings(
        {
            "CLINIC_SCOPE": "full",
            "CLINIC_DEBUG": "1",
            "CLINIC_API_URL": "http://x:9",
            "CLINIC_QUERY_REWRITE": "1",
        }
    )
    assert (result.scope, result.debug, result.api_url) == ("full", True, "http://x:9")
    assert result.query_rewrite is True


def test_query_rewriting_is_opt_in() -> None:
    assert load_settings({}).query_rewrite is False
    assert load_settings({"CLINIC_QUERY_REWRITE": "true"}).query_rewrite is False


def test_load_settings_defaults_when_variables_are_missing_or_empty() -> None:
    result = load_settings({"CLINIC_API_URL": ""})
    assert (result.scope, result.debug) == ("slice", False)
    assert result.api_url == "http://127.0.0.1:8001"


@pytest.mark.parametrize("value", ["0", "", "true", "yes"])
def test_debug_is_on_only_for_exactly_1(value: str) -> None:
    assert load_settings({"CLINIC_DEBUG": value}).debug is False


def test_load_settings_rejects_an_unknown_scope() -> None:
    with pytest.raises(ValueError, match="CLINIC_SCOPE"):
        load_settings({"CLINIC_SCOPE": "everything"})


def test_load_settings_uses_the_real_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINIC_SCOPE", "full")
    assert load_settings().scope == "full"


def test_cache_path_has_one_file_per_scope(settings: Settings) -> None:
    full = dataclasses.replace(settings, scope="full")
    assert cache_path(settings).name == "pages_slice.jsonl"
    assert cache_path(full).name == "pages_full.jsonl"
    assert cache_path(settings).parent == settings.cache_dir


def test_page_indexes_full_scope_drops_the_excluded_pages(settings: Settings) -> None:
    full = dataclasses.replace(settings, scope="full")
    found = page_indexes(full, 4114)
    assert len(found) == 4114 - 62 - (4114 - 3674 + 1)
    assert found[0] == 62 and found[-1] == 3672
    assert found == sorted(found)


def test_page_indexes_slice_scope_is_the_five_ranges(settings: Settings) -> None:
    found = page_indexes(settings, 4114)
    assert len(found) == 188
    assert found[0] == 1240 and found[-1] == 3672
    assert 1240 in found and 1279 in found and 1280 not in found


def test_page_indexes_removes_excluded_pages_from_a_slice(settings: Settings) -> None:
    custom = dataclasses.replace(settings, slice_ranges=((50, 70),))
    assert page_indexes(custom, 4114) == list(range(62, 70))


def test_page_indexes_cuts_ranges_at_the_end_of_the_book(settings: Settings) -> None:
    custom = dataclasses.replace(settings, slice_ranges=((100, 500),), excluded_ranges=())
    assert page_indexes(custom, 200) == list(range(99, 200))


def test_page_indexes_rejects_a_bad_range(settings: Settings) -> None:
    for bad in ((0, 5), (9, 3)):
        custom = dataclasses.replace(settings, slice_ranges=(bad,))
        with pytest.raises(ValueError, match="bad page range"):
            page_indexes(custom, 4114)


def test_pdf_sha256_matches_hashlib(tmp_path: Path) -> None:
    path = tmp_path / "x.pdf"
    path.write_bytes(b"not a real pdf" * 200_000)
    assert pdf_sha256(path) == hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(pdf_sha256(path)) == 64


def test_settings_hash_is_8_hex_characters_and_stable(settings: Settings) -> None:
    first = settings_hash(settings, PDF_HASH)
    assert first == settings_hash(settings, PDF_HASH)
    assert len(first) == 8 and int(first, 16) >= 0


@pytest.mark.parametrize(
    "change",
    [
        {"chunk_max_chars": 700},
        {"chunk_min_chars": 400},
        {"cleanup_version": "2"},
        {"abbreviations": ("e.g.",)},
        {"embedder_name": "other"},
        {"excluded_ranges": ((1, 10),)},
        {"slice_ranges": ((1, 10),)},
    ],
)
def test_settings_hash_changes_with_every_stored_setting(settings: Settings, change: dict) -> None:
    changed = dataclasses.replace(settings, **change)
    assert settings_hash(changed, PDF_HASH) != settings_hash(settings, PDF_HASH)


def test_settings_hash_changes_with_the_pdf(settings: Settings) -> None:
    assert settings_hash(settings, PDF_HASH) != settings_hash(settings, "b" * 64)


def test_settings_hash_ignores_settings_that_do_not_change_what_is_stored(
    settings: Settings,
) -> None:
    other = dataclasses.replace(
        settings, top_k=9, cutoff=0.1, debug=True, api_url="http://y", alternates=0
    )
    assert settings_hash(other, PDF_HASH) == settings_hash(settings, PDF_HASH)


def test_slice_ranges_do_not_change_the_full_book_hash(settings: Settings) -> None:
    full = dataclasses.replace(settings, scope="full")
    moved = dataclasses.replace(full, slice_ranges=((1, 10),))
    assert settings_hash(full, PDF_HASH) == settings_hash(moved, PDF_HASH)


def test_collection_name_has_scope_and_hash(settings: Settings) -> None:
    name = collection_name(settings, PDF_HASH)
    assert name == f"merck19_slice_{settings_hash(settings, PDF_HASH)}"
    full = dataclasses.replace(settings, scope="full")
    assert collection_name(full, PDF_HASH).startswith("merck19_full_")


def test_excluded_ranges_constant_matches_the_design() -> None:
    assert EXCLUDED_RANGES == ((1, 62), (3674, 4114))


def test_load_settings_turns_the_reranker_off_only_for_zero() -> None:
    assert load_settings({}).rerank is True
    assert load_settings({"CLINIC_RERANK": "1"}).rerank is True
    assert load_settings({"CLINIC_RERANK": "0"}).rerank is False


def test_the_rerank_settings_do_not_change_the_collection_name() -> None:
    base = load_settings({})
    other = dataclasses.replace(base, rerank=False, rerank_cutoff=9.0)
    assert collection_name(base, "ab" * 32) == collection_name(other, "ab" * 32)


def test_load_settings_reads_the_selector_and_the_model() -> None:
    assert load_settings({}).selector == "local"
    on = load_settings({"CLINIC_SELECTOR": "llm", "CLINIC_MODEL": "anthropic/claude-sonnet-5.5"})
    assert (on.selector, on.llm_model) == ("llm", "anthropic/claude-sonnet-5.5")
    assert load_settings({"CLINIC_MODEL": ""}).llm_model == "anthropic/claude-haiku-5.5"


def test_load_settings_rejects_an_unknown_selector() -> None:
    with pytest.raises(ValueError, match="CLINIC_SELECTOR"):
        load_settings({"CLINIC_SELECTOR": "gpt"})


def test_the_real_environment_run_loads_the_env_file_without_overriding_the_shell(
    tmp_path, monkeypatch
) -> None:
    import dotenv

    from app import config

    (tmp_path / ".env").write_text("CLINIC_SCOPE=full\nCLINIC_MODEL=from/file\n")
    monkeypatch.setattr(config, "load_dotenv", dotenv.load_dotenv)
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("CLINIC_SCOPE", raising=False)
    monkeypatch.delenv("CLINIC_MODEL", raising=False)
    monkeypatch.setenv("CLINIC_MODEL", "from/shell")
    result = load_settings()
    assert result.scope == "full" and result.llm_model == "from/shell"
    monkeypatch.delenv("CLINIC_SCOPE", raising=False)


def test_a_given_env_never_reads_the_env_file(tmp_path, monkeypatch) -> None:
    import dotenv

    from app import config

    (tmp_path / ".env").write_text("CLINIC_SCOPE=full\n")
    monkeypatch.setattr(config, "load_dotenv", dotenv.load_dotenv)
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("CLINIC_SCOPE", raising=False)
    assert load_settings({}).scope == "slice"
    import os

    assert "CLINIC_SCOPE" not in os.environ


def test_load_settings_reads_the_tool_choice() -> None:
    assert load_settings({}).llm_tool_choice == "force"
    assert load_settings({"CLINIC_TOOL_CHOICE": "auto"}).llm_tool_choice == "auto"
    with pytest.raises(ValueError, match="CLINIC_TOOL_CHOICE"):
        load_settings({"CLINIC_TOOL_CHOICE": "any"})


def test_two_alternates_are_shown_by_default(settings: Settings) -> None:
    assert settings.alternates == 2


def test_the_context_prefix_is_on_by_default_and_changes_the_collection_name(
    settings: Settings,
) -> None:
    assert settings.context_prefix is True
    off = dataclasses.replace(settings, context_prefix=False)
    assert settings_hash(off, PDF_HASH) != settings_hash(settings, PDF_HASH)
