"""The page. Run: streamlit run ui/streamlit_app.py

It talks to the API over HTTP and never imports from the `app` package. The API address
comes from the environment variable CLINIC_API_URL (default http://127.0.0.1:8001). The Streamlit
calls run only inside `main()`, so the helper functions can be tested without a browser.
"""

import html
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
import streamlit as st
from dotenv import dotenv_values

try:  # started as "streamlit run ui/streamlit_app.py": the ui/ folder itself is on the path
    import orca_style
except ImportError:  # imported as ui.streamlit_app (the tests)
    from ui import orca_style

DEFAULT_API_URL = "http://127.0.0.1:8001"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def api_url_setting(env_file: Path = ENV_FILE) -> str:
    """CLINIC_API_URL from the shell, else from `.env`, else the default. Only this one value is
    read from the file, and nothing is put into the environment (the key must stay out of it)."""
    return (
        os.environ.get("CLINIC_API_URL")
        or dotenv_values(env_file).get("CLINIC_API_URL")
        or DEFAULT_API_URL
    )


API_URL = api_url_setting()
QUESTION_MAX_CHARS = 1000  # the API's limit; a test checks it against the settings
NOT_MEDICAL_ADVICE = (
    "Not medical advice. This is a reference lookup for staff. It does not replace a clinician."
)
START_API = f"uvicorn app.main:app --host 127.0.0.1 --port {urlparse(API_URL).port or 8001}"
API_DOWN = f"The API is not running. Start it with: {START_API}"
BAD_QUESTION = f"Type a question of up to {QUESTION_MAX_CHARS} characters."
EMPTY_QUESTION = "Type a question first."
REQUEST_TIMEOUT = 60  # the first question loads the embedding model
HEALTH_TIMEOUT = 5

BOX_FOR_STATUS = {
    "answer": "success",
    "no_answer": "info",
    "refused": "warning",
    "emergency": "error",
    "unavailable": "error",
}


def box_kind(status: str) -> str:
    """Which kind of box shows a status: success, info, warning or error."""
    return BOX_FOR_STATUS.get(status, "error")


def where_line(citation: dict) -> str:
    """ "eBook p. 12 (PDF 22)", or "PDF 22" when the page has no label."""
    label, page = citation.get("page_label", ""), citation["pdf_page"]
    return f"eBook p. {label} (PDF {page})" if label else f"PDF {page}"


def continuation_label(warnings: list[str]) -> str:
    """The heading of the neighbouring-page box. It is never part of the quote."""
    if "continues_next" in warnings:
        return "Continued on the next page (not part of the quote)"
    return "From the end of the previous page (not part of the quote)"


def notice_lines(response: dict) -> list[str]:
    """The lines shown as warnings: the notes of an answer, or the message of any other status."""
    if response["status"] == "answer":
        return list(response.get("notes", []))
    return [response["message"]] if response.get("message") else []


def alternates_heading(count: int, used_by_answer: bool = False) -> str:
    """The heading above the extra passages: "Also found: 1 more passage" or "2 more passages".

    Under a written answer they are not lower-ranked finds but more of the passages it used.
    """
    plural = "" if count == 1 else "s"
    if used_by_answer:
        return f"Also used for this answer: {count} more passage{plural}"
    return f"Also found: {count} more passage{plural} (lower in the ranking)"


def extra_sources_label(passages: list[dict]) -> str:
    """The label of the folded box under a written answer: how many passages, on how many pages."""
    pages = len({p["citation"]["pdf_page"] for p in passages})
    plural = "" if pages == 1 else "s"
    return f"{alternates_heading(len(passages), used_by_answer=True)} (on {pages} page{plural})"


def pages_in_order(passages: list[dict]) -> list[tuple[dict, list[dict]]]:
    """The passages grouped by page, in page order: [(citation, [passage, ...]), ...].

    Within a page the passages keep the order they came in. Every passage is kept as stored.
    """
    groups: dict[int, list[dict]] = {}
    for passage in sorted(passages, key=lambda p: p["citation"]["pdf_page"]):  # a stable sort
        groups.setdefault(passage["citation"]["pdf_page"], []).append(passage)
    return [(group[0]["citation"], group) for group in groups.values()]


WRITTEN_BY_MODEL = (
    "Written by an online model from the book passages shown below it. Check it against the "
    "quote and its page."
)
GAPS_LABEL = "The book passages do not cover: "


ONLINE_MODEL_NOTICE = (
    "Online model on: each question and its 5 candidate passages from the book are sent to "
    "OpenRouter so a model can pick the best one. Never type patient details. The quote shown "
    "is still the book's own text."
)
QUERY_REWRITE_NOTICE = (
    "Online query rewrite on: each eligible question is also sent to OpenRouter alone to create "
    "an alternate search wording. Patient-detail questions are withheld."
)


READER_NOTICE = (
    "Online reader on: each question is sent to OpenRouter (to a Gemini model) to plan the "
    "search, and then again with up to 12 passages from the book so a model can write the "
    "answer. Never type patient details; a question that looks like it holds a person's details "
    "is not sent. The request asks for providers that do not keep or train on what is sent; "
    "that is a request to OpenRouter, not a guarantee."
)


def online_model_notice(health: dict | None) -> str | None:
    """The warning to show while the optional online model is switched on, else None."""
    if not health:
        return None
    notices = []
    if health.get("selector") == "llm":
        notices.append(ONLINE_MODEL_NOTICE)
    if health.get("query_rewrite"):
        notices.append(QUERY_REWRITE_NOTICE)
    if health.get("reader") == "openrouter":
        notices.append(READER_NOTICE)
    return "\n\n".join(notices) or None


def trace_rows(trace: dict) -> list[dict]:
    """One row per hit for the "Why" table."""
    reranked = trace.get("gate") in ("rerank", "reader")  # both carry re-ranker scores
    rows = []
    for hit in trace["hits"]:
        row = {
            "chunk": hit["id"],
            "distance": round(hit["distance"], 3),
            "page": where_line({"page_label": hit["page_label"], "pdf_page": hit["pdf_page"]}),
        }
        if reranked:
            row["score"] = round(hit["score"], 2)
            row["within cutoff"] = hit["score"] >= trace["cutoff"]
        else:
            row["within cutoff"] = hit["distance"] <= trace["cutoff"]
        rows.append(row)
    return rows


def reader_lines(trace: dict) -> list[str]:
    """What the online reader did, in plain words ("local" means it was not used)."""
    state, error = trace.get("reader", "local"), trace.get("reader_error")
    lines = []
    if error and error.startswith("plan_"):
        lines.append(f"The search planner failed ({error[5:]}); the plain question was searched.")
    if state == "openrouter":
        lines.append(
            f"Answer written by {trace.get('llm_model')} from {trace.get('reader_pool')} passages "
            f"({trace.get('reader_cited')} used), after {trace.get('reader_queries')} search "
            "queries (the question included)."
        )
    elif state == "no_answer":
        lines.append(
            f"The online reader found no answer in {trace.get('reader_pool')} passages, so none "
            "is shown."
        )
    elif state == "withheld":
        lines.append(
            "The question looked like it held a person's details, so it was not sent to the "
            "online reader; this result comes from retrieval only."
        )
    elif state == "failed":
        lines.append(f"The online reader failed ({error}); this result comes from retrieval only.")
    elif state == "unverified" and error == "term_not_in_sources":
        lines.append(
            "The written answer was dropped because a rare word of the question (for example a "
            "drug name) is not in the passages it used; the local answer is shown instead."
        )
    elif state == "unverified":
        lines.append(
            "The written answer was dropped because it held a number that its source passages do "
            "not; the stored quote is shown instead."
        )
    return lines


def why_summary(response: dict) -> list[str]:
    """Plain lines for the "Why" panel, apart from the hits table."""
    trace = response["trace"]
    lines = [f"Result: {response['status']}"]
    if trace.get("rule_name"):
        lines.append(f"Rule that fired: {trace['rule_name']} ({trace.get('reason_code')})")
    if trace.get("gate") == "reader":
        lines.append(
            "Gate: the online reader decides (the re-ranker scores below are for comparison)"
        )
    elif trace.get("gate") == "rerank":
        lines.append("Gate: re-ranker score (an answer needs a score at or above the cutoff)")
    else:
        lines.append("Gate: cosine distance (an answer needs a distance at or below the cutoff)")
    if trace.get("selector") == "llm":
        lines.append(
            f"Chosen by the model {trace.get('llm_model')}: {trace.get('chosen_id')} "
            "(the model decides alone; the gate below is for comparison)"
        )
    lines.extend(reader_lines(trace))
    rewrite = trace.get("query_rewrite", "disabled")
    if rewrite != "disabled":
        detail = f"Query rewrite: {rewrite}"
        if trace.get("query_rewrite_error"):
            detail += f" ({trace['query_rewrite_error']})"
        lines.append(detail)
    elif trace.get("selector") == "withheld":
        lines.append(
            "The question looked like it held a person's details, so it was not sent to the "
            "model; this result comes from retrieval only."
        )
    elif trace.get("selector") == "llm_failed":
        lines.append(
            f"The model call failed ({trace.get('selector_error')}); this result comes from "
            "retrieval only."
        )
    lines.append(
        f"Cutoff: {trace['cutoff']}; question length: {trace['question_chars']} characters"
    )
    if trace.get("total_ms") is not None:
        stages = ", ".join(
            f"{label} {trace[key]:.0f}"
            for label, key in (
                ("search", "search_ms"),
                ("rewrite", "rewrite_ms"),
                ("re-rank", "rerank_ms"),
                ("model", "select_ms"),
                ("plan", "plan_ms"),
                ("read", "read_ms"),
            )
            if trace.get(key) is not None
        )
        lines.append(f"Time: {trace['total_ms']:.0f} ms" + (f" ({stages} ms)" if stages else ""))
    if not trace["hits"]:
        lines.append("No search was run." if response["status"] != "no_answer" else "No hits.")
    return lines


def check_health(api_url: str = API_URL) -> tuple[dict | None, str | None]:
    """The /health reply, or an error message when the API cannot be reached."""
    try:
        reply = httpx.get(f"{api_url}/health", timeout=HEALTH_TIMEOUT)
        reply.raise_for_status()
    except httpx.HTTPError:
        return None, API_DOWN
    return reply.json(), None


def ask_api(question: str, api_url: str = API_URL) -> tuple[dict | None, str | None]:
    """Send a question. Returns (response, None) or (None, a message to show)."""
    if not question.strip():
        return None, EMPTY_QUESTION
    try:
        reply = httpx.post(f"{api_url}/ask", json={"question": question}, timeout=REQUEST_TIMEOUT)
    except httpx.HTTPError:
        return None, API_DOWN
    if reply.status_code == 422:
        return None, BAD_QUESTION
    if reply.status_code != 200:
        return None, f"The API returned an error (code {reply.status_code})."
    return reply.json(), None


def quote_block(text: str) -> None:
    """Show text exactly as stored. It is escaped, so characters such as * and _ stay as they are."""
    st.html(f"<blockquote>{html.escape(text)}</blockquote>")


def answer_block(text: str) -> None:
    """The written answer, escaped so that nothing in it is read as markup."""
    st.html(f"<p><strong>{html.escape(text)}</strong></p>")


def show_written_answer(response: dict) -> None:
    """The reader's answer above its sources, with what the book does not cover."""
    with st.container(border=True):
        answer_block(response["answer"])
        for note in response.get("name_notes", []):
            st.caption(note)  # "You asked about Zyvox; the book calls it linezolid."
        st.caption(WRITTEN_BY_MODEL)
        if response.get("answer_gaps"):
            st.info(GAPS_LABEL + response["answer_gaps"])


def show_answer(response: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**{response['framing']}**")
        quote_block(response["quote"])
        st.caption(
            f"Citation: {response['citation']['doc_name']}, {where_line(response['citation'])}"
        )
        for note in notice_lines(response):
            st.warning(note)
        if response.get("continuation"):
            with st.container(border=True):
                st.caption(continuation_label(response["warnings"]))
                quote_block(response["continuation"])
        st.caption(NOT_MEDICAL_ADVICE)
    if response.get("raw_page_text"):
        with st.expander("Show raw page text"):
            st.text(response["raw_page_text"])


def show_alternates(response: dict) -> None:
    """The next-best passages under the answer, each with its own citation and notes."""
    passages = response.get("alternates") or []
    if not passages:
        return
    if response.get("answer"):
        show_extra_sources(passages)
        return
    st.markdown(f"**{alternates_heading(len(passages))}**")
    for passage in passages:
        with st.container(border=True):
            quote_block(passage["quote"])
            st.caption(
                f"Citation: {passage['citation']['doc_name']}, {where_line(passage['citation'])}"
            )
            for note in passage.get("notes", []):
                st.warning(note)
            if passage.get("continuation"):
                with st.container(border=True):
                    st.caption(continuation_label(passage["warnings"]))
                    quote_block(passage["continuation"])


def show_extra_sources(passages: list[dict]) -> None:
    """The other passages a written answer used: folded away, in page order, one heading per page."""
    with st.expander(extra_sources_label(passages)):
        for number, (citation, group) in enumerate(pages_in_order(passages), start=2):
            # the passage above the box is source 1; these are 2, 3, ... in page order
            st.html(orca_style.source_html(number, citation["doc_name"], where_line(citation)))
            shown_notes: set[str] = set()
            for passage in group:
                with st.container(border=True):
                    quote_block(passage["quote"])
                    for note in passage.get("notes", []):
                        if note not in shown_notes:  # the same note once per page, not per chunk
                            shown_notes.add(note)
                            st.warning(note)
                    if passage.get("continuation"):
                        with st.container(border=True):
                            st.caption(continuation_label(passage["warnings"]))
                            quote_block(passage["continuation"])


def show_response(response: dict) -> None:
    """One box type per status, then the "Why" panel."""
    kind = box_kind(response["status"])
    if response["status"] == "answer":
        if response.get("answer"):
            show_written_answer(response)
            st.markdown("**Source passages from the book**")
        show_answer(response)
        show_alternates(response)
    else:
        for line in notice_lines(response):
            getattr(st, kind)(line)
    if response["trace"].get("selector") == "llm_failed":
        st.caption("The model could not be reached, so this is the retrieval-only result.")
    if response["trace"].get("reader") in ("failed", "unverified"):
        st.caption("The online reader could not be used, so this is the stored-quote result.")
    with st.expander("Why this result"):
        for line in why_summary(response):
            st.write(line)
        rows = trace_rows(response["trace"])
        if rows:
            st.table(rows)


APP_NAME = "Clinic Reference Assistant"
COMPOSER_HINT = "Ask what the reference book says…"
SEARCHING = "Searching the book…"


def current_theme() -> str | None:
    """ "light" or "dark" as the viewer has it set, or None when Streamlit cannot say."""
    try:
        return st.context.theme.type
    except Exception:  # noqa: BLE001 - an older Streamlit or a test run: the light palette is used
        return None


def pick_starter(question: str) -> None:
    """A starter card was clicked: ask its question on the next run."""
    st.session_state["starter"] = question


def new_chat() -> None:
    st.session_state["thread"] = []


def show_sidebar(health: dict | None, thread: list[dict]) -> None:
    """The brand, "New chat", what is on, and the questions asked in this browser session."""
    with st.sidebar:
        st.html(orca_style.brand_html("Clinic Reference", "Merck Manual look-up"))
        st.button("New chat", icon=":material/add:", type="primary", on_click=new_chat, key="new")
        if health:
            chips = [(f"{health['chunks']} passages", False), (health["scope"], False)]
            if health.get("reader") == "openrouter":
                chips.append(("online reader on", True))
            if health.get("selector") == "llm":
                chips.append(("online picker on", True))
            st.html(orca_style.status_html(chips))
        if thread:
            st.html(orca_style.history_html([turn["question"] for turn in thread]))


def show_hero() -> None:
    """The empty page: the logo, a line about the book, and four questions to start from."""
    st.html(orca_style.hero_html())
    with st.container(key="starters"):
        columns = st.columns(2)
        for index, (question, hint) in enumerate(orca_style.STARTERS):
            columns[index % 2].button(
                f"{question}  \n:gray[:small[{hint}]]",
                key=f"starter-{index}",
                on_click=pick_starter,
                args=(question,),
                use_container_width=True,
            )


def show_turn(number: int, turn: dict) -> None:
    """One question (a bubble) and its reply (a card with the answer, sources and "Why")."""
    st.html(orca_style.user_bubble_html(turn["question"]))
    with st.container(key=f"reply-{number}"):
        st.html(orca_style.assistant_head_html(APP_NAME))
        if turn["problem"]:
            st.error(turn["problem"])
        else:
            show_response(turn["response"])


def ask_in_thread(question: str, thread: list[dict]) -> None:
    """Send the question and keep the turn for this browser session (nothing is stored on disk)."""
    with st.spinner(SEARCHING):
        response, problem = ask_api(question)
    if problem == EMPTY_QUESTION:
        st.info(problem)  # nothing was sent, so there is no turn to keep
        return
    thread.append({"question": question, "response": response, "problem": problem})


def main() -> None:
    st.set_page_config(page_title=APP_NAME, page_icon=":material/health_and_safety:")
    st.html(orca_style.stylesheet(current_theme()))
    health, error = check_health()
    thread = st.session_state.setdefault("thread", [])
    st.title(APP_NAME)
    st.caption("Ask what the reference book says. You get a quote and its page.")
    if error:
        st.error(error)
    elif not health["index_ready"]:
        st.warning(
            "The index is not ready. Build it with python -m app.index, then restart the API."
        )
    notice = online_model_notice(health)
    if notice:
        st.warning(notice)
    typed = st.chat_input(COMPOSER_HINT, max_chars=QUESTION_MAX_CHARS)
    question = typed or st.session_state.pop("starter", None)
    if question is not None:
        ask_in_thread(question, thread)
    if thread:
        for number, turn in enumerate(thread):
            show_turn(number, turn)
    else:
        show_hero()
    show_sidebar(health, thread)  # after the question was added, so its list is up to date
    st.divider()
    st.caption(NOT_MEDICAL_ADVICE)


if __name__ == "__main__":
    main()
