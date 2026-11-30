from app.abbreviations import expand_question, find_definitions, spells, term_before


def test_a_term_is_found_from_the_initials_before_the_bracket() -> None:
    assert term_before("Chronic obstructive pulmonary disease", "COPD") == (
        "chronic obstructive pulmonary disease"
    )
    assert term_before("signs of acute respiratory distress syndrome", "ARDS") == (
        "acute respiratory distress syndrome"
    )


def test_small_words_inside_a_term_are_kept() -> None:
    assert term_before("and developmental dysplasia of the hip", "DDH") == (
        "developmental dysplasia of the hip"
    )


def test_a_compound_word_can_give_two_letters() -> None:
    assert term_before("with diabetic ketoacidosis", "DKA") == "diabetic ketoacidosis"


def test_words_that_do_not_spell_the_abbreviation_give_nothing() -> None:
    assert term_before("the patient was seen in clinic", "ABG") is None


def test_a_single_word_is_not_a_definition() -> None:
    assert term_before("treated with bisphosphonate", "BP") is None


def test_spells_needs_every_letter_and_every_word() -> None:
    assert spells(["myocardial", "infarction"], ["m", "i"])
    assert not spells(["myocardial", "infarction", "pain"], ["m", "i"])
    assert not spells(["myocardial", "infarction"], ["m", "i", "x"])


def test_find_definitions_keeps_an_abbreviation_with_one_meaning() -> None:
    docs = [
        "Diabetic ketoacidosis (DKA) is serious.",
        "Later, diabetic ketoacidosis (DKA—see p. 883 ) recurs.",
        "Pelvic inflammatory disease (PID) and a pair of unrelated words (XYZ) here.",
    ]
    assert find_definitions(docs) == {
        "DKA": "diabetic ketoacidosis",
        "PID": "pelvic inflammatory disease",
    }


def test_find_definitions_drops_an_abbreviation_with_two_meanings() -> None:
    docs = ["Multiple sclerosis (MS) is rare.", "Mitral stenosis (MS) is a valve problem."]
    assert find_definitions(docs) == {}


def test_expand_replaces_the_abbreviation_with_the_full_term() -> None:
    known = {"DKA": "diabetic ketoacidosis"}
    assert expand_question("DKA insulin rate", known) == "diabetic ketoacidosis insulin rate"
    assert expand_question("what is dka treatment", known) == (
        "what is diabetic ketoacidosis treatment"
    )


def test_expand_leaves_other_questions_unchanged() -> None:
    known = {"DKA": "diabetic ketoacidosis"}
    assert expand_question("insulin rate", known) == "insulin rate"


def test_a_two_letter_abbreviation_must_be_in_capitals() -> None:
    known = {"MS": "multiple sclerosis"}
    assert expand_question("ms of the knee", known) == "ms of the knee"
    assert expand_question("MS of the knee", known) == "multiple sclerosis of the knee"
