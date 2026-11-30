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


def alternates_heading(count: int) -> str:
    """The heading above the extra passages: "Also found: 1 more passage" or "2 more passages"."""
    return f"Also found: {count} more passage{'' if count == 1 else 's'} (lower in the ranking)"


ONLINE_MODEL_NOTICE = (
    "Online model on: each question and its 5 candidate passages from the book are sent to "
    "OpenRouter so a model can pick the best one. Never type patient details. The quote shown "
    "is still the book's own text."
)


def online_model_notice(health: dict | None) -> str | None:
    """The warning to show while the optional online model is switched on, else None."""
    if health and health.get("selector") == "llm":
        return ONLINE_MODEL_NOTICE
    return None


def trace_rows(trace: dict) -> list[dict]:
    """One row per hit for the "Why" table."""
    reranked = trace.get("gate") == "rerank"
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


def why_summary(response: dict) -> list[str]:
    """Plain lines for the "Why" panel, apart from the hits table."""
    trace = response["trace"]
    lines = [f"Result: {response['status']}"]
    if trace.get("rule_name"):
        lines.append(f"Rule that fired: {trace['rule_name']} ({trace.get('reason_code')})")
    if trace.get("gate") == "rerank":
        lines.append("Gate: re-ranker score (an answer needs a score at or above the cutoff)")
    else:
        lines.append("Gate: cosine distance (an answer needs a distance at or below the cutoff)")
    if trace.get("selector") == "llm":
        lines.append(
            f"Chosen by the model {trace.get('llm_model')}: {trace.get('chosen_id')} "
            "(the model decides alone; the gate below is for comparison)"
        )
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
                ("re-rank", "rerank_ms"),
                ("model", "select_ms"),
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


def show_response(response: dict) -> None:
    """One box type per status, then the "Why" panel."""
    kind = box_kind(response["status"])
    if response["status"] == "answer":
        show_answer(response)
        show_alternates(response)
    else:
        for line in notice_lines(response):
            getattr(st, kind)(line)
    if response["trace"].get("selector") == "llm_failed":
        st.caption("The model could not be reached, so this is the retrieval-only result.")
    with st.expander("Why this result"):
        for line in why_summary(response):
            st.write(line)
        rows = trace_rows(response["trace"])
        if rows:
            st.table(rows)


def main() -> None:
    st.set_page_config(page_title="Clinic Reference Assistant")
    st.title("Clinic Reference Assistant")
    st.caption("Ask what the reference book says. You get a quote and its page.")
    health, error = check_health()
    if error:
        st.error(error)
    elif not health["index_ready"]:
        st.warning(
            "The index is not ready. Build it with python -m app.index, then restart the API."
        )
    notice = online_model_notice(health)
    if notice:
        st.warning(notice)
    with st.form("ask"):
        question = st.text_input("Question", max_chars=QUESTION_MAX_CHARS)
        submitted = st.form_submit_button("Ask")
    if submitted:
        response, problem = ask_api(question)
        if problem:
            if problem == EMPTY_QUESTION:
                st.info(problem)
            else:
                st.error(problem)
        else:
            show_response(response)
    st.divider()
    st.caption(NOT_MEDICAL_ADVICE)


if __name__ == "__main__":
    main()
