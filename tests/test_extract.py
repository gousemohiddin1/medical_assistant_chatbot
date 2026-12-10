import json
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from app import extract
from app.extract import (
    BOOK_TITLE,
    WATERMARK_NOTICE,
    Page,
    Placeholder,
    WordLists,
    build_word_lists,
    clean_text,
    contains_dose,
    ends_in_open_number,
    find_placeholders,
    has_page_labels,
    has_print_references,
    hyphen_verdict,
    join_lines,
    join_placeholders,
    load_cache,
    page_count,
    page_edge_flags,
    page_label,
    page_lines,
    read_pages,
    split_candidates,
    strip_footer,
    strip_watermark,
)

# Invented values with the same shape as the real watermark. Never the real address or code.
FAKE_EMAIL = "someone@example.test"
FAKE_CODE = "ABCDEFGH1X"
FAKE_WATERMARK = [
    FAKE_EMAIL,
    FAKE_CODE,
    f"This file is meant for personal use by {FAKE_EMAIL} only.",
    WATERMARK_NOTICE,
    "",
]


def fake_page(*body: str, label: str = "12") -> str:
    """Raw page text: body lines, the footer, then the watermark, as pypdf returns them."""
    footer = [BOOK_TITLE, "Chapter 3. Heart Disorders", label]
    return "\n".join([*body, *footer, *FAKE_WATERMARK])


def blank_pdf(tmp_path: Path, labelled: bool) -> Path:
    writer = PdfWriter()
    for _ in range(4):
        writer.add_blank_page(100, 100)
    if labelled:
        writer.set_page_label(0, 1, style="/r")
        writer.set_page_label(2, 3, style="/D", start=1)
    path = tmp_path / "blank.pdf"
    with path.open("wb") as handle:
        writer.write(handle)
    return path


# --- watermark and footer ---------------------------------------------------------------


def test_strip_watermark_removes_the_four_lines_and_the_blank_line() -> None:
    raw = "first line\nsecond line\n" + "\n".join(FAKE_WATERMARK) + "\n"
    assert strip_watermark(raw) == "first line\nsecond line\n"


def test_strip_watermark_keeps_text_around_the_block() -> None:
    raw = "before\n" + "\n".join(FAKE_WATERMARK) + "\nafter"
    assert strip_watermark(raw) == "before\nafter"


def test_strip_watermark_handles_a_missing_email_line() -> None:
    raw = "text\n\n" + "\n".join(FAKE_WATERMARK[1:]) + "\n"
    result = strip_watermark(raw)
    assert FAKE_CODE not in result and WATERMARK_NOTICE not in result
    assert result.startswith("text")


def test_strip_watermark_leaves_a_block_with_a_different_email_alone() -> None:
    lines = ["other@example.test", *FAKE_WATERMARK[1:]]
    assert strip_watermark("\n".join(lines)) != ""


def test_strip_watermark_leaves_ordinary_text_alone() -> None:
    raw = "Dose is 5 mg.\nSee the table.\n"
    assert strip_watermark(raw) == raw


def test_strip_footer_removes_title_chapter_and_label() -> None:
    lines = ["body one", "body two", BOOK_TITLE, "Chapter 3. Heart Disorders", "12"]
    assert strip_footer(lines, "12") == ["body one", "body two"]


def test_strip_footer_only_looks_at_the_last_lines() -> None:
    lines = ["12", "body", "more", "text", "end"]
    assert strip_footer(lines, "12") == lines


def test_strip_footer_with_no_label_drops_a_page_number_that_follows_the_footer() -> None:
    lines = ["body one", "body two", BOOK_TITLE, "Chapter 3. Heart Disorders", "12"]
    assert strip_footer(lines, "") == ["body one", "body two"]
    assert strip_footer(["body", BOOK_TITLE, "ii"], "") == ["body"]


def test_strip_footer_with_no_label_keeps_a_bare_number() -> None:
    lines = ["body", "text", "12"]
    assert strip_footer(lines, "") == lines


# --- placeholders -----------------------------------------------------------------------


def test_join_placeholders_puts_a_split_placeholder_on_one_line() -> None:
    text = "before\n[\nTable 1-1.\nGlycemic Index\nof Foods\n]\nafter"
    assert join_placeholders(text) == "before\n[Table 1-1. Glycemic Index of Foods]\nafter"


def test_clean_text_joins_a_placeholder_into_the_text() -> None:
    raw = fake_page("During catabolic", "[", "Table 1-1.", "Glycemic Index", "]", "states occur.")
    cleaned = clean_text(raw, "12")
    assert "[Table 1-1. Glycemic Index]" in cleaned
    assert "\n" not in cleaned


def test_find_placeholders_reads_kind_id_and_title() -> None:
    text = "a [Table 12-3. Drug Doses] b [Fig. 4-1. A heart diagram] c"
    assert find_placeholders(text) == [
        Placeholder("Table", "12-3", "Drug Doses"),
        Placeholder("Figure", "4-1", "A heart diagram"),
    ]


def test_find_placeholders_works_across_line_breaks() -> None:
    assert find_placeholders("x [Table 2-1.\nSome\nTitle] y") == [
        Placeholder("Table", "2-1", "Some Title")
    ]


def test_find_placeholders_accepts_a_caption_cut_off_at_the_page_end() -> None:
    found = find_placeholders("end of text [ Fig. 274-2. Level of growth based on age")
    assert found == [Placeholder("Figure", "274-2", "Level of growth based on age")]


@pytest.mark.parametrize(
    "text", ["[see Table 1-1]", "[Table 1-1]", "(Table 1-1. Title)", "[1]", "see Table 1-1."]
)
def test_find_placeholders_ignores_look_alikes(text: str) -> None:
    assert find_placeholders(text) == []


# --- hyphens, units, line joining -------------------------------------------------------


def make_lists(*texts: str) -> WordLists:
    return build_word_lists(Page(i, "", t) for i, t in enumerate(texts))


def test_split_candidates_finds_hyphen_line_ends() -> None:
    lines = ["the inflam-", "mation grew", "a well-", "Known case", "plain end."]
    assert split_candidates(lines) == [(0, "inflam", "mation")]


def test_a_split_word_is_joined_when_the_book_has_the_glued_word() -> None:
    lists = make_lists("Chronic inflammation is common.\ninflammation again.")
    assert join_lines(["the inflam-", "mation grew"], lists) == "the inflammation grew"


def test_a_real_hyphen_is_kept_when_the_book_has_the_hyphenated_form() -> None:
    lists = make_lists("Give a beta-blocker daily. A beta-blocker helps.")
    assert join_lines(["a beta-", "blocker helps"], lists) == "a beta-blocker helps"


def test_a_real_hyphen_is_kept_when_neither_form_is_known() -> None:
    lists = make_lists("Nothing relevant here.")
    assert join_lines(["a well-", "known case"], lists) == "a well-known case"


def test_without_word_lists_no_hyphen_is_dropped() -> None:
    assert join_lines(["inflam-", "mation"]) == "inflam-mation"


def test_hyphen_verdict_prefers_the_commoner_form() -> None:
    lists = WordLists()
    lists.words["nonspecific"] += 1
    lists.compounds["non-specific"] += 5
    assert hyphen_verdict("non", "specific", lists) == "keep"
    lists.words["nonspecific"] += 10
    assert hyphen_verdict("non", "specific", lists) == "join"


def test_compound_with_two_hyphens_keeps_both() -> None:
    lists = make_lists("It is a Spray-and-stretch method.")
    assert join_lines(["use Spray-and-", "stretch now"], lists) == "use Spray-and-stretch now"


def test_a_hyphen_before_a_capital_is_not_a_split() -> None:
    assert join_lines(["the Anti-", "Inflammatory drug"]) == "the Anti- Inflammatory drug"


def test_micro_unit_lines_are_joined_to_the_unit_letters() -> None:
    assert join_lines(["is 30 ", "μ", "g/day. Next"]) == "is 30 μg/day. Next"


def test_micro_sign_survives_cleaning() -> None:
    cleaned = clean_text(fake_page("Give 5", "μ", "g/kg now."), "12")
    assert "5 μg/kg now." in cleaned


def test_superscript_line_is_joined_with_a_space() -> None:
    assert join_lines(["40 mg/m", "2 daily"]) == "40 mg/m 2 daily"


def test_page_lines_drops_blank_lines_watermark_and_footer() -> None:
    raw = fake_page("one", "", "two")
    assert page_lines(raw, "12") == ["one", "two"]


def test_clean_text_removes_watermark_footer_and_extra_spaces() -> None:
    cleaned = clean_text(fake_page("Text   with  gaps.", "Second line."), "12")
    assert cleaned == "Text with gaps. Second line."
    for banned in (FAKE_EMAIL, FAKE_CODE, WATERMARK_NOTICE, BOOK_TITLE, "Chapter 3"):
        assert banned not in cleaned


def test_clean_text_of_an_empty_page_is_empty() -> None:
    assert clean_text("") == ""
    assert clean_text(fake_page(), "12") == ""


def test_build_word_lists_skips_failed_pages_and_split_fragments() -> None:
    pages = [Page(0, "", "x\nthe inflam-\nmation grew."), Page(1, "", "inflam", failed=True)]
    lists = build_word_lists(pages)
    assert lists.words["inflam"] == 0
    assert lists.words["grew"] == 1


# --- dose, references, page edges -------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "300 mg",
        "2 to 4 puffs",
        "30 μg/day",
        "40 mg/m 2",
        "1.5 mg/kg",
        "5% lidocaine patch",
        "40 units",
        "10 U",
        "20 mEq",
        "1 L",
        "2 mg/kg/day",
        "0.5-1 mg",
        "1% hydrocortisone cream",
        "15 mg/mL drops",
        "80 units/kg",
        "20 mEq/kg",
        "100 IU/day",
        "0.5 units/kg/h",
    ],
)
def test_contains_dose_matches_doses(text: str) -> None:
    assert contains_dose(f"Give {text} daily.")


@pytest.mark.parametrize(
    "text",
    [
        "40% of patients",
        "140 mEq/L",
        "5 mg/dL",
        "10 ng/mL",
        "3 days",
        "5 cm",
        "12 yr",
        "INR 2.5",
        "SpO2 94%",
        "120/80 mm Hg",
        "37 °C",
        "40 U/L",
        "4 mmol/L",
        "10 units/dL",
    ],
)
def test_contains_dose_ignores_measurements(text: str) -> None:
    assert not contains_dose(f"Noted {text} today.")


@pytest.mark.parametrize(
    "text",
    [
        "appetite stimulants such as oral corticosteroids (dexamethasone 2 to",
        "give prednisone 10",
        "give 2 to 4",
        "range of 5 -",
        "dose is 0.5 ",
    ],
)
def test_ends_in_open_number_finds_a_dose_cut_before_its_unit(text: str) -> None:
    assert ends_in_open_number(text)


@pytest.mark.parametrize(
    "text",
    [
        "Give 5 mg.",
        "Give 5 mg and",
        "the drug is given to",
        "see Table 194-4 for more",
        "",
    ],
)
def test_ends_in_open_number_ignores_text_that_does_not_end_on_a_number(text: str) -> None:
    assert not ends_in_open_number(text)


def test_has_print_references() -> None:
    assert has_print_references("(see p. 375 )")
    assert has_print_references("see pp. 12-14")
    assert not has_print_references("treated with p.o. dosing")
    assert not has_print_references("the cap. was removed")


def test_page_edge_flags_for_a_first_chunk_in_lowercase() -> None:
    assert page_edge_flags("antacids (eg, Ca) are used.", True, False) == (True, False)
    assert page_edge_flags("Antacids are used.", True, False) == (False, False)


def test_page_edge_flags_for_a_last_chunk_without_final_punctuation() -> None:
    assert page_edge_flags("Initial treatment is Ca-based", False, True) == (False, True)
    for end in ".?!":
        assert page_edge_flags(f"It ends{end}", False, True) == (False, False)


def test_page_edge_flags_ignore_chunks_in_the_middle_of_a_page() -> None:
    assert page_edge_flags("continues in lowercase and", False, False) == (False, False)


def test_page_edge_flags_for_a_single_chunk_page_can_flag_both() -> None:
    assert page_edge_flags("continues and", True, True) == (True, True)


def test_page_edge_flags_of_empty_text_are_false() -> None:
    assert page_edge_flags("  ", True, True) == (False, False)


# --- labels, reading pages, cache -------------------------------------------------------


def test_page_label_reads_roman_and_decimal_labels(tmp_path: Path) -> None:
    reader = PdfReader(blank_pdf(tmp_path, labelled=True))
    assert has_page_labels(reader)
    assert [page_label(reader, i) for i in range(4)] == ["i", "ii", "1", "2"]


def test_page_label_is_empty_when_the_pdf_has_no_labels(tmp_path: Path) -> None:
    reader = PdfReader(blank_pdf(tmp_path, labelled=False))
    assert not has_page_labels(reader)
    assert [page_label(reader, i) for i in range(4)] == [""] * 4


def test_read_pages_yields_pages_in_order_with_labels(tmp_path: Path) -> None:
    pages = list(read_pages(blank_pdf(tmp_path, labelled=True), [2, 0]))
    assert [(p.pdf_index, p.label, p.failed) for p in pages] == [(2, "1", False), (0, "i", False)]
    assert all(p.raw_text == "" for p in pages)


def test_read_pages_skips_a_page_that_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    class BadPage:
        def extract_text(self) -> str:
            raise ValueError("broken page")

    class GoodPage:
        def extract_text(self) -> str:
            return "fine text"

    class FakeReader:
        def __init__(self, _path: Path) -> None:
            self.trailer = {"/Root": {}}
            self.pages = [GoodPage(), BadPage(), GoodPage()]

    monkeypatch.setattr(extract, "PdfReader", FakeReader)
    pages = list(read_pages(tmp_path / "x.pdf", [0, 1, 2]))
    assert [p.failed for p in pages] == [False, True, False]
    assert pages[1].raw_text == "" and pages[2].raw_text == "fine text"
    assert "page 1 could not be read" in capsys.readouterr().out


def test_load_cache_reads_text_by_index(tmp_path: Path) -> None:
    path = tmp_path / "pages.jsonl"
    rows = [
        {"pdf_index": 7, "label": "x", "text": "seven"},
        {"pdf_index": 2, "label": "y", "text": "two"},
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert load_cache(path) == {7: "seven", 2: "two"}


def test_load_cache_of_a_missing_file_is_empty(tmp_path: Path) -> None:
    assert load_cache(tmp_path / "nothing.jsonl") == {}


def test_page_count_counts_the_pages(tmp_path: Path) -> None:
    assert page_count(blank_pdf(tmp_path, labelled=False)) == 4
