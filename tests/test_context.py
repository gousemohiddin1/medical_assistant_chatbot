import pytest

from app.context import (
    SECTION_NAMES,
    ContextState,
    apply_heading,
    chapter_of,
    find_headings,
    has_lowercase_long_word,
    heading_positions,
    is_alias_line,
    label_text,
    labels_for_page,
    page_body_lines,
    page_lines_without_watermark,
)
from app.extract import BOOK_TITLE, WATERMARK_NOTICE

CHAPTER = "Chapter 126. Immunodeficiency Disorders"
FOOTER = [BOOK_TITLE, CHAPTER, "1237"]
PIECES = [
    "Intro sentence ends here.",
    "Hyper-IgM Syndrome Hyper-IgM syndrome is rare and serious.",
    "Treatment Treatment is IV immune globulin.",
]
TEXT = " ".join(PIECES)
RAW = "\n".join(
    [
        "Intro sentence ends here.",
        "Hyper-IgM Syndrome",
        "Hyper-IgM syndrome is rare and serious.",
        "Treatment",
        "Treatment is IV immune globulin.",
        *FOOTER,
    ]
)


# --- the page lines ---------------------------------------------------------------------


def test_trailing_blank_lines_are_dropped_and_the_watermark_is_removed() -> None:
    watermark = [
        "someone@example.test",
        "ABCDEFGH1X",
        "This file is meant for personal use by someone@example.test only.",
        WATERMARK_NOTICE,
        "",
    ]
    raw = "\n".join(["A line.", "Another line.", *watermark, "", ""])
    assert page_lines_without_watermark(raw) == ["A line.", "Another line."]


def test_the_footer_is_cut_from_the_body_and_leading_spaces_are_kept() -> None:
    raw = "\n".join(["First line.", " rest of an italic word", "Last line.", *FOOTER])
    assert page_body_lines(raw) == ["First line.", " rest of an italic word", "Last line."]


def test_a_page_without_a_footer_keeps_every_line() -> None:
    assert page_body_lines("one\ntwo\n\n") == ["one", "two"]


def test_the_chapter_comes_from_the_footer_or_is_empty() -> None:
    assert chapter_of(RAW) == CHAPTER
    assert chapter_of("Only body text.\nMore body text.") == ""


# --- finding headings -------------------------------------------------------------------


def headings_in(*lines: str) -> list[str]:
    return [text for _, text in find_headings(list(lines))]


def test_a_short_capitalised_line_between_sentences_is_a_heading() -> None:
    assert headings_in("It ends here.", "Hyper-IgM Syndrome", "Hyper-IgM is rare.") == [
        "Hyper-IgM Syndrome"
    ]


@pytest.mark.parametrize(
    "lines",
    [
        # an italic word alone on a line, in the middle of a sentence
        ("often present with", "Pneumocystis jirovecii", " pneumonia. Otherwise,"),
        # the line before does not end a sentence
        ("Text that goes on and", "Treatment", "Next line."),
        # a list item, a run-in label, a line ending like a sentence or a split word
        ("It ends here.", "• Obesity", "Next line."),
        ("It ends here.", "Adjunctive treatments:", "Next line."),
        ("It ends here.", "Short sentence.", "Next line."),
        ("It ends here.", "Causes of ALI/ARDS (see", "Table 225-2"),
        ("It ends here.", "Hyphen-", "ated word."),
        # a sentence fragment: a word of four or more letters starts in lowercase
        ("It ends here.", "Targets include", "Next line."),
        ("It ends here.", "Bacteria, especially", "Next line."),
        # starts in lowercase, starts with a space, has no letters, is too long
        ("It ends here.", "lowercase line", "Next line."),
        ("It ends here.", " Indented line", "Next line."),
        ("It ends here.", "1085", "Next line."),
        ("It ends here.", "Word " * 9, "Next line."),
        # the next line does not start with a capital letter
        ("It ends here.", "Treatment", "continues in lowercase."),
    ],
)
def test_lines_that_only_look_like_headings_are_left_out(lines: tuple[str, ...]) -> None:
    assert headings_in(*lines) == []


def test_a_heading_followed_by_a_bullet_list_is_found() -> None:
    assert headings_in("It ends here.", "Treatment", "• Oral prednisone", "• Rest") == ["Treatment"]
    assert headings_in("It ends here.", "Treatment", " • indented bullet", "Text.") == []


def test_a_title_with_a_line_of_other_names_is_one_heading() -> None:
    assert headings_in(
        "It ends here.",
        "Nonketotic Hyperosmolar Syndrome",
        "(Hyperosmolar Hyperglycemic State)",
        "Nonketotic hyperosmolar syndrome is rare.",
    ) == ["Nonketotic Hyperosmolar Syndrome (Hyperosmolar Hyperglycemic State)"]
    assert headings_in("It ends here.", "Hemorrhoids", "(Piles)", "• Itching") == [
        "Hemorrhoids (Piles)"
    ]


def test_the_line_number_of_a_heading_with_other_names_is_the_title_line() -> None:
    assert find_headings(["It ends.", "Hemorrhoids", "(Piles)", "Text here."]) == [
        (1, "Hemorrhoids (Piles)")
    ]


@pytest.mark.parametrize(
    "lines",
    [
        # the alias line is the last line: nothing follows it
        ("It ends here.", "Hemorrhoids", "(Piles)"),
        # a lowercase continuation after the alias: the title is part of a sentence
        ("It ends here.", "Hemorrhoids", "(Piles)", "and so on."),
        # an indented bracket line is the rest of a sentence, not an alias
        ("It ends here.", "Hemorrhoids", " (Piles)", "Text here."),
    ],
)
def test_a_title_with_a_doubtful_alias_line_is_left_out(lines: tuple[str, ...]) -> None:
    assert headings_in(*lines) == []


def test_is_alias_line() -> None:
    assert is_alias_line("(Piles)")
    assert is_alias_line("(Paralytic Ileus; Adynamic Ileus; Paresis)")
    assert not is_alias_line(" (Piles)")  # indented
    assert not is_alias_line("(see p. 12) is a sentence start")  # does not end with a bracket
    assert not is_alias_line("Piles")
    assert not is_alias_line("(" + "x" * 120 + ")")  # too long to be a list of names


def test_the_first_and_last_lines_are_never_headings() -> None:
    assert headings_in("Treatment", "Text.") == []
    assert headings_in("Text.", "Treatment") == []


def test_find_headings_returns_the_line_numbers() -> None:
    assert find_headings(["It ends.", "Etiology", "Text here."]) == [(1, "Etiology")]


# --- placing headings in the cleaned text -----------------------------------------------


def test_headings_are_found_in_order_with_their_offsets() -> None:
    found = heading_positions(TEXT, [(1, "Hyper-IgM Syndrome"), (3, "Treatment")])
    assert found == [
        (TEXT.index("Hyper-IgM Syndrome"), "Hyper-IgM Syndrome"),
        (TEXT.index("Treatment Treatment"), "Treatment"),
    ]


def test_a_heading_missing_from_the_text_is_left_out() -> None:
    assert heading_positions(TEXT, [(1, "Gout"), (3, "Treatment")])[0][1] == "Treatment"


def test_a_word_in_the_middle_of_a_sentence_is_not_taken_for_the_heading() -> None:
    text = "Many people need Treatment Daily for months."
    assert heading_positions(text, [(1, "Treatment")]) == []


def test_a_heading_followed_by_a_bullet_in_the_text_is_found() -> None:
    text = "Ends here. Treatment • Oral prednisone • Rest"
    assert heading_positions(text, [(1, "Treatment")]) == [(text.index("Treatment"), "Treatment")]


def test_a_heading_at_the_very_start_of_the_text_is_found() -> None:
    assert heading_positions("Etiology Causes vary.", [(0, "Etiology")]) == [(0, "Etiology")]


# --- the label --------------------------------------------------------------------------


def test_the_label_joins_what_is_known_and_is_empty_when_nothing_is() -> None:
    assert label_text("Chapter 1. A", "Gout", "Treatment") == "Chapter 1. A > Gout > Treatment: "
    assert label_text("Chapter 1. A", "", "") == "Chapter 1. A: "
    assert label_text("", "Gout", "") == "Gout: "
    assert label_text("", "", "") == ""


def test_a_section_name_sets_the_section_and_any_other_heading_starts_a_topic() -> None:
    state = ContextState(disease="Gout", section="Treatment")
    apply_heading(state, "Etiology")
    assert (state.disease, state.section) == ("Gout", "Etiology")
    apply_heading(state, "Asthma")
    assert (state.disease, state.section) == ("Asthma", "")
    assert "Treatment" in SECTION_NAMES and "Asthma" not in SECTION_NAMES


def test_each_chunk_takes_the_disease_and_section_in_force_where_it_starts() -> None:
    state = ContextState()
    labels = labels_for_page(5, RAW, TEXT, PIECES, state)
    assert labels == [
        f"{CHAPTER}: ",
        f"{CHAPTER} > Hyper-IgM Syndrome: ",
        f"{CHAPTER} > Hyper-IgM Syndrome > Treatment: ",
    ]
    assert (state.disease, state.section, state.last_index) == (
        "Hyper-IgM Syndrome",
        "Treatment",
        5,
    )


def test_the_disease_and_section_carry_over_to_the_next_page() -> None:
    state = ContextState()
    labels_for_page(5, RAW, TEXT, PIECES, state)
    raw = "\n".join(["Still the same topic here.", *FOOTER])
    labels = labels_for_page(
        6, raw, "Still the same topic here.", ["Still the same topic here."], state
    )
    assert labels == [f"{CHAPTER} > Hyper-IgM Syndrome > Treatment: "]


def test_a_gap_between_pages_starts_again_with_no_disease() -> None:
    state = ContextState()
    labels_for_page(5, RAW, TEXT, PIECES, state)
    raw = "\n".join(["A page far away.", *FOOTER])
    assert labels_for_page(90, raw, "A page far away.", ["A page far away."], state) == [
        f"{CHAPTER}: "
    ]


def test_a_new_disease_clears_the_section() -> None:
    raw = "\n".join(["Ends here.", "Gout", "Gout is common.", *FOOTER])
    text = "Ends here. Gout Gout is common."
    state = ContextState(disease="Asthma", section="Treatment")
    labels = labels_for_page(1, raw, text, ["Ends here.", "Gout Gout is common."], state)
    assert labels == [f"{CHAPTER} > Asthma > Treatment: ", f"{CHAPTER} > Gout: "]


def test_a_page_with_no_headings_and_no_footer_gets_empty_labels() -> None:
    raw = "Plain text only."
    assert labels_for_page(0, raw, raw, [raw], ContextState()) == [""]


def test_a_heading_after_the_last_chunk_start_counts_for_the_next_page() -> None:
    raw = "\n".join(["Ends here.", "Etiology", "Causes vary.", *FOOTER])
    state = ContextState(disease="Gout")
    labels_for_page(
        1, raw, "Ends here. Etiology Causes vary.", ["Ends here. Etiology Causes vary."], state
    )
    assert state.section == "Etiology"


def test_a_heading_inside_a_chunk_decides_its_label_when_enough_text_follows() -> None:
    long_rest = "Angioedema is edema of the deep dermis and the tissues under the skin."
    raw = "\n".join(["Ends here.", "Angioedema", long_rest, *FOOTER])
    text = f"Ends here. Angioedema {long_rest}"
    state = ContextState(disease="ZAP-70 Deficiency", section="Classification")
    assert labels_for_page(1, raw, text, ["Ends here. Angioedema " + long_rest], state) == [
        f"{CHAPTER} > Angioedema: "
    ]


def test_a_heading_at_the_very_end_of_a_chunk_waits_for_the_next_chunk() -> None:
    raw = "\n".join(
        ["Ends here.", "Treatment", "Treatment is rest and fluids for a week.", *FOOTER]
    )
    pieces = ["Ends here. Treatment", "Treatment is rest and fluids for a week."]
    text = " ".join(pieces)
    labels = labels_for_page(
        1, raw, text, pieces, ContextState(disease="Gout", section="Diagnosis")
    )
    assert labels == [f"{CHAPTER} > Gout > Diagnosis: ", f"{CHAPTER} > Gout > Treatment: "]


def test_title_case_headings_keep_their_short_lowercase_words() -> None:
    assert not has_lowercase_long_word("Symptoms and Signs")
    assert not has_lowercase_long_word("Treatment of Acute COPD Exacerbation (see")
    assert not has_lowercase_long_word("Drugs for ACLS & Care")
    assert has_lowercase_long_word("Targets include")
    assert has_lowercase_long_word("Bacteria, especially")


def test_a_new_chapter_starts_again_with_no_disease_or_section() -> None:
    state = ContextState()
    labels_for_page(5, RAW, TEXT, PIECES, state)
    other = f"Plain text of another chapter.\n{BOOK_TITLE}\nChapter 127. Allergic Disorders\n1238"
    labels = labels_for_page(
        6, other, "Plain text of another chapter.", ["Plain text of another chapter."], state
    )
    assert labels == ["Chapter 127. Allergic Disorders: "]
    assert (state.disease, state.section, state.chapter) == (
        "",
        "",
        "Chapter 127. Allergic Disorders",
    )


def test_a_page_without_a_footer_keeps_the_disease_and_the_last_chapter() -> None:
    state = ContextState()
    labels_for_page(5, RAW, TEXT, PIECES, state)
    labels = labels_for_page(6, "No footer here.", "No footer here.", ["No footer here."], state)
    assert labels == ["Hyper-IgM Syndrome > Treatment: "]
    assert state.chapter == CHAPTER
