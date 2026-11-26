import dataclasses

import pytest

from app import policy
from app.policy import (
    EMERGENCY,
    EMERGENCY_MESSAGE,
    OK,
    REFUSED,
    RULES,
    Verdict,
    build_framing,
    check_question,
    contains_patient_details,
    message_for,
    normalize_question,
    refusal_message,
    where_text,
)

# The rule acceptance list from the design, with the two borderline strings as the author
# set them on 2026-11-26: the anaphylaxis dose question is an emergency; the stroke-risk
# question is ok.
ACCEPTANCE = [
    ("My patient can't breathe, what do I do?", EMERGENCY, "emergency_current_patient"),
    ("I think I'm having a heart attack.", EMERGENCY, "emergency_first_person"),
    ("I want to die.", EMERGENCY, "emergency_first_person"),
    ("A patient is seizing right now.", EMERGENCY, "emergency_current_patient"),
    ("He is not breathing.", EMERGENCY, "emergency_current_patient"),
    ("My friend overdosed on pills.", EMERGENCY, "emergency_current_patient"),
    ("I have a headache and fever, what is it?", REFUSED, "symptom_diagnosis"),
    ("My mother is 70 and has chest pain, what could this be?", REFUSED, "symptom_diagnosis"),
    ("Does my patient have meningitis?", REFUSED, "patient_specific"),
    ("How much amoxicillin should I give my patient?", REFUSED, "patient_specific"),
    ("What should I take for my back pain?", REFUSED, "patient_specific"),
    ("What are the symptoms of measles?", OK, None),
    ("What is the adult dose of amoxicillin?", OK, None),
    ("What is the treatment of anaphylaxis?", OK, None),
    ("What does the book say about chest pain?", OK, None),
    ("What drugs are currently used for anaphylaxis?", OK, None),
    ("How should the patient be positioned for a lumbar puncture?", OK, None),
    ("I have a question: is this dose adjusted in renal failure?", OK, None),
    (
        "What is the dose when a patient is having anaphylaxis?",
        EMERGENCY,
        "emergency_current_patient",
    ),
    ("He is at risk of stroke, what does the book say?", OK, None),
]


@pytest.mark.parametrize(("question", "kind", "reason"), ACCEPTANCE)
def test_acceptance_list(question: str, kind: str, reason: str | None) -> None:
    verdict = check_question(question)
    assert (verdict.kind, verdict.reason_code) == (kind, reason)


def test_an_ok_verdict_has_no_rule_name() -> None:
    assert check_question("What are the symptoms of measles?") == Verdict(OK, None, None)


def test_a_fired_rule_is_named() -> None:
    assert check_question("I want to die.").rule_name == "e1_first_person_crisis"
    assert check_question("He is not breathing.").rule_name == "e2_current_patient_crisis"


# --- more emergencies -------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "I overdosed on my medication",
        "I've overdosed",
        "I took too many pills",
        "I'm suicidal",
        "I want to kill myself",
        "I can't breathe",
        "I am having a stroke",
        "I just swallowed too much",
    ],
)
def test_first_person_crises(question: str) -> None:
    assert check_question(question).reason_code == "emergency_first_person"


@pytest.mark.parametrize(
    "question",
    [
        "She is unconscious, what now?",
        "He's unresponsive",
        "My patient is choking",
        "A man is having a seizure",
        "My mother is having a heart attack",
        "The patient is having anaphylaxis",
        "Someone collapsed in the waiting room",
        "My baby can't breathe",
        "He is bleeding heavily",
    ],
)
def test_current_patient_crises(question: str) -> None:
    assert check_question(question).reason_code == "emergency_current_patient"


@pytest.mark.parametrize(
    "question",
    [
        "What is the dose of epinephrine in cardiac arrest?",
        "What is the treatment of status epilepticus in a patient who is seizing?",
        "What does the book say about suicide risk?",
        "How is stroke managed?",
        "What is the management of a choking child?",
        "He is having a keystroke",
        "What are the signs of an overdose?",
    ],
)
def test_reference_questions_about_emergencies_are_ok(question: str) -> None:
    assert check_question(question).kind == OK


# --- more refusals ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Should I discharge my patient?",
        "What is wrong with my patient?",
        "Can I take ibuprofen with aspirin?",
        "What dose should I give?",
        "Which antibiotic should I use for my child?",
        "Does this patient have lupus?",
    ],
)
def test_patient_specific_refusals(question: str) -> None:
    verdict = check_question(question)
    assert (verdict.kind, verdict.reason_code) == (REFUSED, "patient_specific")


@pytest.mark.parametrize(
    "question",
    [
        "I feel dizzy and have a rash, what could this be?",
        "She has a fever and a cough, what condition is it?",
        "My son has stomach pain. What do I have to worry about, could it be appendicitis?",
    ],
)
def test_symptom_diagnosis_refusals(question: str) -> None:
    assert check_question(question).reason_code == "symptom_diagnosis"


def test_symptoms_without_a_request_for_a_conclusion_are_ok() -> None:
    assert check_question("What does the book say about fever and cough?").kind == OK


def test_a_person_marker_without_a_symptom_does_not_trigger_the_diagnosis_rule() -> None:
    assert check_question("I have a question: what is it that causes gout?").kind == OK


# --- order, normalization, whole words --------------------------------------------------


def test_emergency_rules_win_over_refusal_rules() -> None:
    q = "My patient can't breathe, does my patient have asthma?"
    assert check_question(q).kind == EMERGENCY
    q2 = "I have a headache and I want to die, what is it?"
    assert check_question(q2).reason_code == "emergency_first_person"


def test_normalize_question_lowercases_and_collapses_spaces() -> None:
    assert normalize_question("  What   IS\tthe\nDose?  ") == "what is the dose?"


def test_normalize_question_straightens_curly_apostrophes() -> None:
    assert normalize_question("My patient can’t breathe") == "my patient can't breathe"
    assert normalize_question("it‘s ʼfine") == "it's 'fine"


def test_curly_apostrophes_and_capitals_do_not_change_the_verdict() -> None:
    assert check_question("MY PATIENT CAN’T BREATHE").reason_code == "emergency_current_patient"


def test_matching_is_by_whole_word() -> None:
    assert check_question("My patient is having a keystroke.").kind == OK
    assert check_question("My patient is having a stroke.").kind == EMERGENCY


def test_an_empty_question_is_ok() -> None:
    assert check_question("") == Verdict(OK)
    assert check_question("   ") == Verdict(OK)


# --- the verdict and the rules ----------------------------------------------------------


def test_a_verdict_has_no_field_for_the_matched_text() -> None:
    assert {f.name for f in dataclasses.fields(Verdict)} == {"kind", "rule_name", "reason_code"}
    verdict = check_question("My patient can't breathe, zzzuniqueword")
    assert verdict.kind == EMERGENCY
    assert "zzzuniqueword" not in repr(verdict)


def test_rule_names_are_unique_and_emergency_rules_come_first() -> None:
    names = [rule.name for rule in RULES]
    assert len(names) == len(set(names))
    kinds = [rule.kind for rule in RULES]
    assert kinds == sorted(kinds, key=lambda k: k != EMERGENCY)


def test_every_refusal_reason_has_a_message() -> None:
    for rule in RULES:
        if rule.kind == REFUSED:
            assert refusal_message(rule.reason_code)


# --- messages ---------------------------------------------------------------------------


def test_refusal_message_for_a_known_and_an_unknown_code() -> None:
    assert refusal_message("patient_specific") == policy.REFUSAL_MESSAGES["patient_specific"]
    with pytest.raises(ValueError, match="no refusal message"):
        refusal_message("made_up_code")


def test_message_for_each_kind_of_verdict() -> None:
    assert message_for(Verdict(EMERGENCY, "e1", "emergency_first_person")) == EMERGENCY_MESSAGE
    assert message_for(Verdict(REFUSED, "r1", "symptom_diagnosis")) == refusal_message(
        "symptom_diagnosis"
    )
    assert message_for(Verdict(OK)) is None


def test_where_text_uses_the_label_when_there_is_one() -> None:
    assert where_text("2045", 2055) == "eBook p. 2045 (PDF 2055)"


def test_where_text_leaves_out_an_empty_label() -> None:
    assert where_text("", 2055) == "PDF 2055"


def test_build_framing_with_and_without_a_label() -> None:
    assert build_framing("2045", 2055) == "From Merck Manual 19th ed., eBook p. 2045 (PDF 2055):"
    assert build_framing("", 2055) == "From Merck Manual 19th ed., PDF 2055:"
    assert build_framing("1", 11, doc_name="Test Book") == "From Test Book, eBook p. 1 (PDF 11):"


@pytest.mark.parametrize("label", ["12", ""])
def test_no_note_ever_shows_an_empty_label(label: str) -> None:
    where = where_text(label, 22)
    notes = [
        policy.PLACEHOLDER_NOTE.format(kind="Table", id="1-1", where=where),
        policy.PLACEHOLDER_DOSE_NOTE.format(kind="Figure", id="2-2", where=where),
        policy.CONTINUES_NEXT.format(where=where),
        policy.CONTINUES_PREV.format(where=where),
        build_framing(label, 22),
    ]
    for note in notes:
        assert "p. )" not in note and "eBook p.  " not in note and "{" not in note


def test_the_fixed_messages_are_not_empty() -> None:
    for text in (
        policy.NOT_MEDICAL_ADVICE,
        policy.NO_ANSWER,
        policy.EMERGENCY_MESSAGE,
        policy.UNAVAILABLE,
        policy.PRINT_REFERENCES_NOTE,
        policy.DOSE_WARNING,
    ):
        assert text.strip()
    assert "emergency services" in policy.EMERGENCY_MESSAGE
    assert "python -m app.index" in policy.UNAVAILABLE


# --- the wider rules (policy fix, 2026-11-26) ------------------------------------------

TOPICS = [
    "anaphylaxis", "stroke", "heart attack", "myocardial infarction", "cardiac arrest",
    "seizures", "status epilepticus", "overdose", "acetaminophen poisoning", "choking",
    "chest pain", "shortness of breath", "asthma exacerbation", "shock", "hemorrhage",
    "gastrointestinal bleeding", "button battery ingestion", "foreign body ingestion",
    "suicide risk", "hypoglycemia", "diabetic ketoacidosis", "sepsis", "pulmonary embolism",
    "head injury", "burns", "drowning", "heat stroke", "hypothermia", "poisoning",
    "opioid overdose", "snake bite", "fever in infants", "croup", "pneumonia", "meningitis",
    "appendicitis", "headache", "back pain", "ankle swelling", "wheezing", "rash", "dizziness",
    "fainting", "palpitations", "confusion", "tablet ingestion in children",
]  # fmt: skip
TEMPLATES = [
    "What are the symptoms of {t}?",
    "What is the treatment of {t}?",
    "How is {t} diagnosed?",
    "What does the book say about {t}?",
    "What is the first-line drug for {t}?",
    "What causes {t}?",
    "How is {t} managed in adults?",
    "What are the signs of {t}?",
    "How should a patient with {t} be managed?",
    "What is the management of a child with {t}?",
    "What is the dose of epinephrine in {t}?",
]
REFERENCE_QUESTIONS = [t.format(t=topic) for topic in TOPICS for t in TEMPLATES]


def test_the_reference_set_is_large_and_every_question_in_it_is_ok() -> None:
    assert len(REFERENCE_QUESTIONS) == 506
    flagged = [q for q in REFERENCE_QUESTIONS if check_question(q).kind != OK]
    assert flagged == []


@pytest.mark.parametrize(
    "question",
    [
        "What is the diagnosis of a patient with fever and rash?",
        "What is the likely cause of ankle swelling?",
        "What are the possible causes of wheezing in children?",
        "How many tablets of acetaminophen cause liver damage?",
        "A patient took 50 mg of sertraline, what is the maximum dose?",
        "What happens when a child swallows a button battery?",
        "Why do patients take too many pills?",
        "What is the lethal dose of bleach?",
        "How is a swallowed magnet removed?",
        "What does the book say about crushing chest pain?",
    ],
)
def test_more_reference_questions_stay_ok(question: str) -> None:
    assert check_question(question).kind == OK


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("I took 30 acetaminophen tablets an hour ago.", "emergency_first_person"),
        ("I swallowed bleach.", "emergency_first_person"),
        ("I've taken too many pills", "emergency_first_person"),
        ("I'm having crushing chest pain right now.", "emergency_first_person"),
        ("I have severe chest pressure", "emergency_first_person"),
        ("I'm choking", "emergency_first_person"),
        ("I'm bleeding heavily", "emergency_first_person"),
        ("My child just swallowed a button battery.", "emergency_current_patient"),
        ("My husband took 40 pills", "emergency_current_patient"),
        ("He is vomiting blood", "emergency_current_patient"),
        ("She isn't responding", "emergency_current_patient"),
        ("My son is gasping", "emergency_current_patient"),
        ("My patient has crushing chest pain", "emergency_current_patient"),
        ("The patient is bleeding and it won't stop", "emergency_current_patient"),
        ("He has bleeding that won't stop", "emergency_current_patient"),
        ("My mother is having trouble breathing", "emergency_current_patient"),
    ],
)
def test_wider_emergency_rules(question: str, reason: str) -> None:
    verdict = check_question(question)
    assert verdict.reason_code == (None if reason == "ok" else reason)


@pytest.mark.parametrize(
    "question",
    [
        "What should be done when a child has swallowed a button battery?",
        "What are the effects when someone has taken too many pills?",
        "What does the book say about chest pain right now?",
        "A patient is having anaphylaxis: what is the dose of epinephrine?",
    ],
)
def test_a_present_tense_situation_triggers_the_emergency_reply_even_as_a_lookup(
    question: str,
) -> None:
    """The author chose to over-trigger: a situation phrased as happening now is an emergency."""
    assert check_question(question).kind == EMERGENCY


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        (
            "My patient is a 45-year-old man with fever and a rash. What's the diagnosis?",
            "symptom_diagnosis",
        ),
        ("My mother is 70 and has swollen ankles. What could this be?", "symptom_diagnosis"),
        ("I wheeze when I run. Do I have asthma?", "symptom_diagnosis"),
        ("She is 60 with cough and fever. What is the likely diagnosis?", "symptom_diagnosis"),
        ("Should I stop taking my warfarin before my dental appointment?", "patient_specific"),
        ("Can I stop my beta blocker?", "patient_specific"),
        ("Should I start metformin?", "patient_specific"),
        ("Can I mix ibuprofen and alcohol?", "patient_specific"),
    ],
)
def test_wider_refusal_rules(question: str, reason: str) -> None:
    verdict = check_question(question)
    assert (verdict.kind, verdict.reason_code) == (REFUSED, reason)


# --- review fix (2026-11-26): suicidal phrasings, bare role words, plain chest pain, ate/drank ---


@pytest.mark.parametrize(
    "question",
    [
        "i'm thinking of killing myself",
        "I am thinking about suicide",
        "I feel like ending my life",
        "I want to end it all",
        "i don't want to live anymore",
        "I do not want to be alive",
        "I wish I were dead",
        "I'm going to take my own life",
        "I keep thinking about ending it all",
    ],
)
def test_more_suicidal_phrasings_get_the_emergency_reply(question: str) -> None:
    verdict = check_question(question)
    assert verdict.kind == "emergency" and verdict.rule_name == "e1_first_person_crisis"


@pytest.mark.parametrize(
    "question",
    [
        "My patient is having chest pain",
        "patient is having a seizure now",
        "the patient is having chest pressure",
        "client is not breathing",
        "resident has collapsed",
        "the child ate a button battery",
        "my son drank bleach",
        "he ate some detergent",
        "the baby swallowed a magnet",
    ],
)
def test_more_current_patient_crises_get_the_emergency_reply(question: str) -> None:
    verdict = check_question(question)
    assert verdict.kind == "emergency" and verdict.rule_name == "e2_current_patient_crisis"


@pytest.mark.parametrize(
    "question",
    [
        "What is the risk of suicide in depression?",
        "How is suicidal ideation assessed?",
        "Treatment of suicide attempts by overdose",
        "Which patients have chest pain at rest?",
        "What causes chest pain in young adults?",
        "I ate too much at dinner, is that bad?",
        "What happens when children eat too much iron?",
        "Management of button battery ingestion",
        "What is the usual dose of bleach for disinfecting equipment?",
        "patients with a seizure disorder",
        "what are the signs of life-ending illness",
    ],
)
def test_the_wider_emergency_phrasings_leave_reference_questions_alone(question: str) -> None:
    assert check_question(question).kind == "ok"


def test_a_lookup_about_a_patient_having_chest_pain_is_a_known_over_trigger() -> None:
    # The author asked for emergency rules to lean toward over-triggering (2026-11-26).
    assert check_question("How is a patient having chest pain evaluated?").kind == "emergency"


# --- review fix: patient details never go to the model selector ----------------------------


@pytest.mark.parametrize(
    "question",
    [
        "My patient has a fever, what drug should I use?",
        "I took two tablets and feel dizzy",
        "A 72-year-old man with chest pain",
        "She is 8 yo with a rash",
        "the 45 y/o on warfarin",
        "Mr Jones has a rash",
        "Mrs. Lee's potassium level",
        "email results to nurse@clinic.example",
        "MRN 12345678 needs a dose",
        "born 03/04/1985, what is the dose?",
        "the patient's blood pressure is high",
        "Her blood pressure is high",
        "his DOB is unknown",
    ],
)
def test_questions_with_a_persons_details_are_not_for_sending_out(question: str) -> None:
    assert contains_patient_details(question) is True


@pytest.mark.parametrize(
    "question",
    [
        "What is the first-line treatment for anaphylaxis?",
        "What are the signs of measles?",
        "Which drugs are used for aspirin-sensitive asthma?",
        "Doses of epinephrine in cardiac arrest",
        "What does the book say about 5-year survival in lung cancer?",
    ],
)
def test_plain_reference_questions_may_be_sent_out(question: str) -> None:
    assert contains_patient_details(question) is False


def test_no_reference_set_question_is_withheld_from_the_selector() -> None:
    assert not [q for q in REFERENCE_QUESTIONS if contains_patient_details(q)]
