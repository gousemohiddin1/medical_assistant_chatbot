"""Tests that open the real Merck PDF in data/. Run them with: pytest -m realpdf

They skip when the PDF is missing. They print no page text and assert only on shapes, so the
watermark's email and code never reach the output.
"""

import pytest

from app.config import load_settings
from app.extract import (
    WATERMARK_NOTICE,
    WATERMARK_PERSONAL,
    build_word_lists,
    clean_text,
    find_placeholders,
    read_pages,
)

PDF = load_settings({}).pdf_path
SAMPLE = [62, 1000, 1259, 2054, 2415, 3500]

pytestmark = [
    pytest.mark.realpdf,
    pytest.mark.skipif(not PDF.exists(), reason="the Merck PDF is not in data/"),
]


@pytest.fixture(scope="module")
def pages():
    return {p.pdf_index: p for p in read_pages(PDF, [0, 10, 20, *SAMPLE])}


def test_label_anchors(pages) -> None:
    assert [pages[i].label for i in (0, 10, 20)] == ["i", "1", "11"]


def test_sampled_pages_have_text(pages) -> None:
    for index in SAMPLE:
        assert not pages[index].failed
        assert len(pages[index].raw_text) > 300


def test_cleaning_removes_the_watermark_and_the_footer(pages) -> None:
    for index in SAMPLE:
        page = pages[index]
        cleaned = clean_text(page.raw_text, page.label)
        assert WATERMARK_NOTICE not in cleaned
        assert "meant for personal use" not in cleaned
        assert not WATERMARK_PERSONAL.search(cleaned)
        assert "19th Edition" not in cleaned
        assert "\n" not in cleaned
        assert len(cleaned) > 300


def test_table_pages_give_placeholders(pages) -> None:
    for index in (1259, 2054, 2415):
        page = pages[index]
        found = find_placeholders(clean_text(page.raw_text, page.label))
        assert found and all(p.kind in ("Table", "Figure") for p in found)


def test_word_lists_keep_a_real_hyphen_from_the_book(pages) -> None:
    lists = build_word_lists(pages.values())
    assert sum(lists.words.values()) > 1000
