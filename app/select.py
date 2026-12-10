"""The optional model selector (Milestone 2): a model picks one chunk id, or "none".

The model is reached through OpenRouter with `httpx` (OpenAI-style chat format). It sees the
question and the top chunks (id and stored text, nothing else) and must call one tool,
`choose_chunk`, whose argument is limited to those ids plus "none". It never writes the quote:
`ask()` prints the stored chunk. Anything other than exactly one valid tool call is a failure
(`SelectorError` with a short reason code) and the caller falls back to the Step A answer.
The key is read from the environment, is never stored in `Settings`, and is never logged.
"""

import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import httpx

from app.config import TOOL_CHOICES, Settings
from app.policy import SELECTOR_PROMPT

NONE_ID = "none"
TOOL_NAME = "choose_chunk"
KEY_VARIABLE = "OPENROUTER_API_KEY"
PROVIDER = "anthropic"  # the request asks OpenRouter to use only this provider, no fallback
RETRY_STATUS_FROM = 500  # a 5xx status or a timeout gets one retry; a 4xx does not
REWRITE_TOOL = "rewrite_question"
REWRITE_PROMPT = (
    "Rewrite the user's reference-book question as one concise search query using likely standard "
    "medical terminology and useful synonyms. Preserve the requested fact and do not answer it, "
    "add assumptions, or include patient details not present in the question. Return only the "
    "alternate query through the tool."
)

# (chunk id, stored text) for each candidate, in the order the model should see them
Candidates = Sequence[tuple[str, str]]


class SelectorError(Exception):
    """The selection failed. `reason` is a short code; no key and no text is ever in it."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Selection:
    chunk_id: str  # one of the given ids, or NONE_ID
    model: str
    tokens_sent: int | None = None
    tokens_received: int | None = None


Selector = Callable[[str, Candidates], Selection]
"""Takes the question and the candidates; returns a Selection or raises SelectorError."""


def build_request(
    question: str, candidates: Candidates, model: str, max_tokens: int, tool_choice: str = "force"
) -> dict[str, object]:
    """The JSON body for one selection. It holds the question and the candidates, nothing else.

    `tool_choice` "force" requires the choose_chunk call; "auto" lets the model decide to call it
    (some models, such as Sonnet 5.5, reject a forced choice). Either way the reply is checked
    strictly: anything but exactly one valid choose_chunk call is a failure.

    The chunks go in as a JSON list so a chunk can never be mistaken for part of the prompt.
    """
    ids = [chunk_id for chunk_id, _ in candidates]
    chunks = [{"id": chunk_id, "text": text} for chunk_id, text in candidates]
    user = f"Question: {question}\n\nChunks (JSON):\n{json.dumps(chunks, ensure_ascii=False)}"
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": SELECTOR_PROMPT},
            {"role": "user", "content": user},
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": TOOL_NAME,
                    "description": "Choose the chunk that directly answers the question, or none.",
                    "parameters": {
                        "type": "object",
                        "properties": {"chunk_id": {"type": "string", "enum": [*ids, NONE_ID]}},
                        "required": ["chunk_id"],
                        "additionalProperties": False,
                    },
                },
            }
        ],
        "tool_choice": (
            {"type": "function", "function": {"name": TOOL_NAME}}
            if tool_choice == "force"
            else "auto"
        ),
        "provider": {"only": [PROVIDER], "allow_fallbacks": False},
    }


def build_rewrite_request(question: str, model: str, max_tokens: int) -> dict[str, object]:
    """The OpenRouter request for one alternate search wording; no book text is included."""
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": REWRITE_PROMPT},
            {"role": "user", "content": f"Question (JSON): {json.dumps(question)}"},
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": REWRITE_TOOL,
                    "description": "Return one concise alternate search query.",
                    "parameters": {
                        "type": "object",
                        "properties": {"alternate_query": {"type": "string"}},
                        "required": ["alternate_query"],
                        "additionalProperties": False,
                    },
                },
            }
        ],
        "tool_choice": {"type": "function", "function": {"name": REWRITE_TOOL}},
        "provider": {"only": [PROVIDER], "allow_fallbacks": False},
    }


def parse_rewrite_reply(body: object) -> str:
    """Read one bounded, single-line alternate query from the required tool call."""
    try:
        calls = body["choices"][0]["message"]["tool_calls"]  # type: ignore[index]
        if not isinstance(calls, list) or len(calls) != 1:
            raise SelectorError("bad_rewrite_reply")
        function = calls[0].get("function") if isinstance(calls[0], dict) else None
        if not isinstance(function, dict) or function.get("name") != REWRITE_TOOL:
            raise SelectorError("bad_rewrite_reply")
        arguments = json.loads(function.get("arguments") or "")
    except SelectorError:
        raise
    except (KeyError, IndexError, TypeError, ValueError):
        raise SelectorError("bad_rewrite_reply") from None
    if not isinstance(arguments, dict) or set(arguments) != {"alternate_query"}:
        raise SelectorError("bad_rewrite_reply")
    alternate = arguments["alternate_query"]
    if not isinstance(alternate, str):
        raise SelectorError("bad_rewrite_reply")
    alternate = " ".join(alternate.split())
    if not alternate or len(alternate) > 500:
        raise SelectorError("bad_rewrite_query")
    return alternate


def parse_reply(body: object, ids: Sequence[str], model: str) -> Selection:
    """The Selection in a reply body, or SelectorError. Strict: exactly one valid tool call."""
    try:
        message = body["choices"][0]["message"]  # type: ignore[index]
    except (KeyError, IndexError, TypeError):
        raise SelectorError("bad_reply") from None
    if not isinstance(message, dict):
        raise SelectorError("bad_reply")
    calls = message.get("tool_calls") or []
    if not isinstance(calls, list) or len(calls) != 1:
        raise SelectorError("no_tool_call" if not calls else "many_tool_calls")
    # Any text beside the tool call is ignored (models often add a sentence under "auto"): only
    # the chosen id is used, and it is checked below.
    function = calls[0].get("function") if isinstance(calls[0], dict) else None
    if not isinstance(function, dict) or function.get("name") != TOOL_NAME:
        raise SelectorError("wrong_tool")
    try:
        arguments = json.loads(function.get("arguments") or "")
    except (TypeError, ValueError):
        raise SelectorError("bad_arguments") from None
    if not isinstance(arguments, dict) or set(arguments) != {"chunk_id"}:
        raise SelectorError("bad_arguments")
    chosen = arguments["chunk_id"]
    if not isinstance(chosen, str) or chosen not in (*ids, NONE_ID):
        raise SelectorError("bad_id")
    usage = body.get("usage") if isinstance(body, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    return Selection(
        chunk_id=chosen,
        model=model,
        tokens_sent=usage.get("prompt_tokens"),
        tokens_received=usage.get("completion_tokens"),
    )


class OpenRouterSelector:
    """Calls OpenRouter once per question. With no key every call fails with `no_key`."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout_s: float,
        max_tokens: int,
        transport: httpx.BaseTransport | None = None,
        tool_choice: str = "force",
    ) -> None:
        if tool_choice not in TOOL_CHOICES:
            raise ValueError(f"tool_choice must be one of {TOOL_CHOICES}, not {tool_choice!r}")
        self.tool_choice = tool_choice
        self._api_key = api_key
        self.model = model
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.max_tokens = max_tokens
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def __repr__(self) -> str:
        return f"OpenRouterSelector(model={self.model!r})"  # the key is never shown

    def __call__(self, question: str, candidates: Candidates) -> Selection:
        if not self._api_key:
            raise SelectorError("no_key")
        body = build_request(question, candidates, self.model, self.max_tokens, self.tool_choice)
        reply = self._post(body)
        return parse_reply(reply, [chunk_id for chunk_id, _ in candidates], self.model)

    def rewrite_question(self, question: str) -> str:
        """Generate one alternate query from the question alone."""
        if not self._api_key:
            raise SelectorError("no_key")
        body = build_rewrite_request(question, self.model, self.max_tokens)
        return parse_rewrite_reply(self._post(body))

    def _post(self, body: dict[str, object], attempt: int = 1) -> object:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            response = self._client.post(self.url, json=body, headers=headers)
        except httpx.TimeoutException:
            if attempt == 1:
                return self._post(body, attempt + 1)
            raise SelectorError("timeout") from None
        except httpx.HTTPError:
            raise SelectorError("network") from None
        status = response.status_code
        if status == httpx.codes.TOO_MANY_REQUESTS:
            raise SelectorError("rate_limit")
        if status >= RETRY_STATUS_FROM and attempt == 1:
            return self._post(body, attempt + 1)
        if status >= RETRY_STATUS_FROM:
            raise SelectorError("server_error")
        if status >= httpx.codes.BAD_REQUEST:
            raise SelectorError("http_error")
        try:
            return response.json()
        except ValueError:
            raise SelectorError("bad_reply") from None


def make_selector(
    settings: Settings,
    model: str | None = None,
    transport: httpx.BaseTransport | None = None,
    tool_choice: str | None = None,
) -> OpenRouterSelector:
    """A selector for `model` (default: the settings' model), with the key from the environment.

    `tool_choice` defaults to the settings' value."""
    return OpenRouterSelector(
        os.environ.get(KEY_VARIABLE),
        model or settings.llm_model,
        settings.llm_base_url,
        settings.llm_timeout_s,
        settings.llm_max_tokens,
        transport,
        tool_choice or settings.llm_tool_choice,
    )


def load_selector(settings: Settings) -> OpenRouterSelector | None:
    """The selector when `CLINIC_SELECTOR=llm`, otherwise None (Step A, fully local)."""
    if settings.selector != "llm":
        return None
    selector = make_selector(settings)
    if not os.environ.get(KEY_VARIABLE):
        print(
            f"warning: {KEY_VARIABLE} is not set; every model call will fail and fall back "
            "to the retrieval answer",
            file=sys.stderr,
        )
    return selector


def load_query_rewriter(settings: Settings) -> Callable[[str], str] | None:
    """The optional query rewriter, off unless explicitly enabled in settings."""
    if not settings.query_rewrite:
        return None
    return make_selector(settings).rewrite_question
