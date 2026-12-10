"""The optional online reader (S1G): a planner that writes search queries, and a reader that answers.

Two calls, both to OpenRouter (OpenAI-style chat format) through `httpx`:

1. The planner sees the question alone and returns up to 3 short search queries. It splits a
   multi-part question and swaps a brand drug name for its generic name. No book text is sent.
2. The reader sees the question and up to 12 numbered book passages and returns a short answer, the
   ids of the passages it used, and what the passages do not cover. It may answer "null".

The reader never replaces the book: every answer must name at least one passage it was given, the
caller shows those stored passages next to the answer, and a reply that breaks the format is a
failure (`ReaderError` with a short reason code) so the caller can fall back to the stored quote.
The request asks OpenRouter to use only providers that do not keep or train on prompts. The key
(`OPENROUTER_API_KEY`, the same one the optional selector uses) is read from the environment,
travels in a header (never in the URL), is never stored in `Settings` and is never logged.
Anything that looks like an e-mail address is removed first.
"""

import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import Settings
from app.policy import PLAN_PROMPT, READ_PROMPT

KEY_VARIABLE = "OPENROUTER_API_KEY"
RETRY_STATUS_FROM = 500  # a 5xx status or a timeout gets one retry; a 4xx does not
MAX_QUERIES = 3
MAX_QUERY_CHARS = 300
MAX_ANSWER_CHARS = 2500
PLAN_MAX_TOKENS = 300
ADDRESS = re.compile(r"\S+@\S+")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
# An answer that opens by saying the passages do not cover the question is not an answer, even when
# the model forgot to return null (measured: one such reply on 87 questions). Only the start of the
# answer is checked, up to the first ";" or full stop, so a real answer that admits a gap later on
# ("... the passages do not specify the dose") is kept.
SAYS_NOT_COVERED = re.compile(
    r"^\W*(?:(?:based on|according to|from)\b[^,.;]{0,60},\s*)?"
    r"(?:(?:the|these|this|those|given|provided)\s+)*"
    r"(?:passages?|text|texts|book|excerpts?|sources?|context)\b(?:\s+[A-Za-z]+){0,3}?\s+"
    r"(?:do(?:es)?\s+not|did\s+not|don't|doesn't|cannot|can't|fail(?:s)?\s+to)\s+"
    r"(?:\w+\s+){0,2}?(?:mention|address|cover|contain|provide|specify|state|say|describe|discuss|"
    r"include|answer|offer|give)\b"
    r"|^\W*there\s+(?:is|are)\s+no\s+(?:information|mention|data|details?)\b[^.;]{0,80}"
    r"\b(?:passages?|text|book|excerpts?|sources?|context)\b",
    re.IGNORECASE,
)


class ReaderError(Exception):
    """The planner or the reader failed. `reason` is a short code; no key and no text is in it."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Passage:
    """One book passage as the reader sees it. `id` is "c1", "c2", ... in the order given."""

    id: str
    where: str  # for example "eBook p. 12 (PDF 22)"
    topic: str  # the chapter > disease > section label, may be empty
    text: str


@dataclass(frozen=True)
class Reading:
    answer: str | None  # None when the passages do not answer the question
    source_ids: tuple[str, ...]  # passage ids the answer used (empty only when answer is None)
    not_covered: str  # parts of the question the passages do not cover, may be empty
    model: str
    tokens_sent: int | None = None
    tokens_received: int | None = None


class AnswerReader(Protocol):
    """What `ask()` needs: a planner and a reader. `OpenRouterReader` is the real one."""

    def plan(self, question: str) -> list[str]:
        """The question first, then up to 3 search queries; raises ReaderError."""
        ...

    def read(self, question: str, passages: Sequence[Passage]) -> Reading:
        """A Reading of the passages; raises ReaderError."""
        ...


def numbers_unsupported(answer: str, sources: Sequence[str]) -> list[str]:
    """The numbers in the answer that do not appear in the source passages' text.

    A dose or a percentage the model wrote but the book did not say is the worst thing a reader
    can do, so the caller refuses to show such an answer. Measured (as a substring test) on 87 answers: 1 was flagged.
    """
    known = set(NUMBER.findall(" ".join(sources)))
    return [number for number in NUMBER.findall(answer) if number not in known]


def says_not_covered(answer: str) -> bool:
    """True when the answer opens by saying the passages do not cover the question."""
    return SAYS_NOT_COVERED.match(answer) is not None


def redact_addresses(text: str) -> str:
    """Replace anything that looks like an e-mail address, so it is never sent out."""
    return ADDRESS.sub("[redacted]", text)


def _body(model: str, system: str, user: str, max_tokens: int) -> dict[str, object]:
    """An OpenRouter chat request that asks for a JSON reply at temperature 0.

    `data_collection: deny` limits routing to providers that do not store or train on prompts.
    """
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
        "provider": {"data_collection": "deny"},
    }


def build_plan_request(
    question: str, model: str, max_tokens: int = PLAN_MAX_TOKENS
) -> dict[str, object]:
    """The planner request. It holds the question and nothing else."""
    return _body(model, PLAN_PROMPT, redact_addresses(question), max_tokens)


def build_read_request(
    question: str, passages: Sequence[Passage], model: str, max_tokens: int
) -> dict[str, object]:
    """The reader request: the question and the passages as a JSON list.

    The passages go in as JSON so a passage can never be mistaken for part of the prompt.
    """
    items = [
        {"id": p.id, "where": p.where, "topic": p.topic, "text": redact_addresses(p.text)}
        for p in passages
    ]
    user = f"Question: {redact_addresses(question)}\n\nPassages (JSON):\n" + json.dumps(
        items, ensure_ascii=False
    )
    return _body(model, READ_PROMPT, user, max_tokens)


def _json_object(body: object, code: str) -> tuple[dict, dict]:
    """The JSON object in the reply text, and the usage block. ReaderError(code) when missing."""
    try:
        text = body["choices"][0]["message"]["content"]  # type: ignore[index]
        found = re.search(r"\{.*\}", text, re.DOTALL)
        data = json.loads(found.group(0)) if found else None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise ReaderError(code) from None
    if not isinstance(data, dict):
        raise ReaderError(code)
    usage = body.get("usage")  # type: ignore[union-attr]
    return data, usage if isinstance(usage, dict) else {}


def parse_plan_reply(body: object, question: str) -> list[str]:
    """The search queries in a planner reply, or ReaderError.

    The question itself always comes first, then the planner's queries (at most 3, one line each,
    no duplicates): the original wording is searched too, so a planner mistake cannot lose a hit.
    """
    data, _ = _json_object(body, "bad_plan")
    raw = data.get("queries")
    if not isinstance(raw, list) or not raw:
        raise ReaderError("bad_plan")
    queries: list[str] = []
    for item in raw[:MAX_QUERIES]:
        if not isinstance(item, str):
            raise ReaderError("bad_plan")
        line = " ".join(item.split())
        if not line or len(line) > MAX_QUERY_CHARS:
            raise ReaderError("bad_plan")
        queries.append(line)
    return list(dict.fromkeys([question, *queries]))


def parse_read_reply(body: object, ids: Sequence[str], model: str) -> Reading:
    """The Reading in a reader reply, or ReaderError. Strict about what may be answered."""
    data, usage = _json_object(body, "bad_reply")
    answer = data.get("answer")
    sources = data.get("sources") or []
    not_covered = data.get("not_covered") or ""
    if answer is not None and not isinstance(answer, str):
        raise ReaderError("bad_reply")
    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        raise ReaderError("bad_reply")
    if not isinstance(not_covered, str):
        raise ReaderError("bad_reply")
    answer = " ".join(answer.split()) or None if answer else None
    chosen = tuple(dict.fromkeys(sources))
    if answer is not None and says_not_covered(answer):
        # It wrote a refusal as if it were an answer: treat it as "the passages do not answer".
        not_covered = not_covered or answer
        answer = None
    if any(source not in ids for source in chosen):
        raise ReaderError("bad_source")  # it named a passage it was not given
    if answer is None:
        chosen = ()
    elif not chosen:
        raise ReaderError("no_source")  # an answer must name where it came from
    elif len(answer) > MAX_ANSWER_CHARS:
        raise ReaderError("answer_too_long")
    return Reading(
        answer=answer,
        source_ids=chosen,
        not_covered=" ".join(not_covered.split()),
        model=model,
        tokens_sent=usage.get("prompt_tokens"),
        tokens_received=usage.get("completion_tokens"),
    )


class OpenRouterReader:
    """Calls OpenRouter once for the plan and once for the reading. With no key every call fails."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout_s: float,
        max_tokens: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.max_tokens = max_tokens
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def __repr__(self) -> str:
        return f"OpenRouterReader(model={self.model!r})"  # the key is never shown

    def plan(self, question: str) -> list[str]:
        """The question plus up to 3 planner queries, original first."""
        if not self._api_key:
            raise ReaderError("no_key")
        return parse_plan_reply(self._post(build_plan_request(question, self.model)), question)

    def read(self, question: str, passages: Sequence[Passage]) -> Reading:
        """One reading of the passages."""
        if not self._api_key:
            raise ReaderError("no_key")
        body = build_read_request(question, passages, self.model, self.max_tokens)
        return parse_read_reply(self._post(body), [p.id for p in passages], self.model)

    def _post(self, body: dict[str, object], attempt: int = 1) -> object:
        headers = {"Authorization": f"Bearer {self._api_key or ''}"}
        try:
            response = self._client.post(self.url, json=body, headers=headers)
        except httpx.TimeoutException:
            if attempt == 1:
                return self._post(body, attempt + 1)
            raise ReaderError("timeout") from None
        except httpx.HTTPError:
            raise ReaderError("network") from None
        status = response.status_code
        if status == httpx.codes.TOO_MANY_REQUESTS:
            raise ReaderError("rate_limit")  # a limit will not clear in a second: no retry
        if status >= RETRY_STATUS_FROM and attempt == 1:
            return self._post(body, attempt + 1)
        if status >= RETRY_STATUS_FROM:
            raise ReaderError("server_error")
        if status in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise ReaderError("bad_key")
        if status == httpx.codes.PAYMENT_REQUIRED:
            raise ReaderError("no_credit")  # the OpenRouter account is out of credit
        if status >= httpx.codes.BAD_REQUEST:
            raise ReaderError("http_error")
        try:
            return response.json()
        except ValueError:
            raise ReaderError("bad_reply") from None


def make_reader(
    settings: Settings, transport: httpx.BaseTransport | None = None
) -> OpenRouterReader:
    """A reader for the settings' model, with the key from the environment."""
    return OpenRouterReader(
        os.environ.get(KEY_VARIABLE),
        settings.reader_model,
        settings.llm_base_url,
        settings.reader_timeout_s,
        settings.reader_max_tokens,
        transport,
    )


def load_reader(settings: Settings) -> OpenRouterReader | None:
    """The reader when `CLINIC_READER=openrouter`, otherwise None (the stored quote, fully local)."""
    if settings.reader != "openrouter":
        return None
    reader = make_reader(settings)
    if not os.environ.get(KEY_VARIABLE):
        print(
            f"warning: {KEY_VARIABLE} is not set; every reader call will fail and fall back "
            "to the stored quote",
            file=sys.stderr,
        )
    return reader
