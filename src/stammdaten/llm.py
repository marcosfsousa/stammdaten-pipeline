"""The Groq adapter (D14, D28): the only module on the LLM side of the package.
One hosted model behind a thin interface; no deterministic module imports it
(rule 2)."""

import hashlib
import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

import jsonschema

from stammdaten.store import Store

MODEL_ID = "openai/gpt-oss-20b"
SEED = 14
REASONING_EFFORT = "medium"
# Groq's default cut a 57-header answer at 2,048 tokens, reasoning included (D28, 13.11.2026)
MAX_COMPLETION_TOKENS = 8192
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
USER_AGENT = "stammdaten-pipeline/0.1"
TIMEOUT_S = 60
USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")



def load_key(env_file: Path) -> str | None:
    """GROQ_API_KEY from the environment, else from the gitignored .env file (D28)."""
    if os.environ.get("GROQ_API_KEY"):
        return os.environ["GROQ_API_KEY"]
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "GROQ_API_KEY":
                return value.strip().strip('"').strip("'")
    return None

@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    body: bytes
    headers: dict[str, str] = field(repr=False)


def build_request(api_key: str | None, messages: list[dict], schema: dict, *,
                  strict: bool = True, max_completion_tokens: int = MAX_COMPLETION_TOKENS) -> HttpRequest:
    """One chat-completions call with D28's pinned parameters. The body is
    byte-stable for the same call and never holds the key."""
    if not api_key or not api_key.strip():
        raise ValueError("no API key: set GROQ_API_KEY")
    body = {
        "model": MODEL_ID,
        "messages": messages,
        "temperature": 0,
        "seed": SEED,
        "reasoning_effort": REASONING_EFFORT,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "response", "schema": schema, "strict": strict},
        },
        "max_completion_tokens": max_completion_tokens,
    }
    return HttpRequest(
        method="POST",
        url=ENDPOINT,
        body=json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


Transport = Callable[[HttpRequest, float], HttpResponse]


def urllib_transport(request: HttpRequest, timeout: float) -> HttpResponse:
    """Sends one request; an HTTP error status is a response, not an exception."""
    http = urllib.request.Request(request.url, data=request.body, headers=request.headers,
                                  method=request.method)
    try:
        with urllib.request.urlopen(http, timeout=timeout) as response:
            return HttpResponse(response.status, dict(response.headers), response.read())
    except urllib.error.HTTPError as error:
        return HttpResponse(error.code, dict(error.headers), error.read())


class LLMError(Exception):
    """A call that gave no valid object. `cause` is a code, never response text."""

    outcome = ""

    def __init__(self, cause: str | None, status: int | None = None, finish_reason: str | None = None,
                 usage: dict | None = None):
        super().__init__(f"{self.outcome}: {cause} (status {status})")
        self.cause = cause
        self.status = status
        self.finish_reason = finish_reason
        self.usage = usage  # the tokens a 200 spent, failed or not (PR #89 review)


class LLMSchemaViolation(LLMError):
    outcome = "schema_violation"


class LLMEmpty(LLMError):
    outcome = "empty"


class LLMHTTPError(LLMError):
    outcome = "http_error"


@runtime_checkable
class LLM(Protocol):
    """The interface the pipeline uses and its tests fake (D14)."""

    def complete_json(self, *, prompt_version: str, messages: list[dict], schema: dict) -> dict: ...


class GroqLLM:
    """One call to the pinned model per `complete_json`, no retries, and one
    `llm_call` stage event per call, failures included (D28)."""

    def __init__(self, store: Store, api_key: str | None, transport: Transport = urllib_transport):
        if not api_key or not api_key.strip():
            raise ValueError("no API key: set GROQ_API_KEY")
        self._store = store
        self._key = api_key
        self._transport = transport

    def complete_json(self, *, prompt_version: str, messages: list[dict], schema: dict) -> dict:
        if not prompt_version or not prompt_version.strip():
            raise ValueError("an LLM call needs a prompt version")
        if self._store.batch_id is None:
            raise RuntimeError("an LLM call outside an open batch would go unlogged")
        jsonschema.Draft202012Validator.check_schema(schema)
        request = build_request(self._key, messages, schema)
        event = {"model": MODEL_ID, "prompt_version": prompt_version,
                 "request_sha256": hashlib.sha256(request.body).hexdigest()}
        # once the request may have gone out, every way out of here logs exactly one event
        status = None
        try:
            response = self._transport(request, TIMEOUT_S)
            status = response.status
            event["request_id"] = _header(response.headers, "x-request-id")
            result, finish_reason, usage = _interpret(response, schema)
        except LLMError as failure:
            self._log(event, failure.outcome, status=status, cause=failure.cause,
                      finish_reason=failure.finish_reason, usage=failure.usage)
            raise
        except Exception as error:
            failure = LLMHTTPError(type(error).__name__, status)
            self._log(event, failure.outcome, status=status, cause=failure.cause)
            raise failure from error
        self._log(event, "valid", status=status, finish_reason=finish_reason, usage=usage)
        return result

    def _log(self, event: dict, outcome: str, **details) -> None:
        self._store.log_stage("llm_call", {**event, "outcome": outcome,
                                           "cause": None, "finish_reason": None, "usage": None, **details})


def _header(headers: dict[str, str], name: str) -> str | None:
    return next((value for key, value in headers.items() if key.lower() == name), None)


def _interpret(response: HttpResponse, schema: dict) -> tuple[dict, str | None, dict | None]:
    """The parsed object, finish reason and usage of a valid response; raises
    the failure's LLMError otherwise (D28 amended)."""
    try:
        body = json.loads(response.body)
    except ValueError:
        raise LLMHTTPError("malformed_response", response.status) from None
    if response.status != 200:
        error = body.get("error") if isinstance(body, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        if response.status == 400 and code == "json_validate_failed":
            if error.get("failed_generation"):
                raise LLMSchemaViolation(code, response.status)
            raise LLMEmpty(code, response.status)
        raise LLMHTTPError(code, response.status)
    # usage is bookkeeping: an unreadable one doesn't make a valid answer invalid, and a
    # failed 200 logs it too, since a cut answer's tokens decide the limit (D28, 13.11.2026)
    raw_usage = body.get("usage") if isinstance(body, dict) else None
    raw_usage = raw_usage if isinstance(raw_usage, dict) else {}
    usage = {key: raw_usage.get(key) for key in USAGE_KEYS}
    try:
        choice = body["choices"][0]
        content = choice["message"]["content"]
        finish_reason = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError):
        raise LLMHTTPError("malformed_response", response.status, usage=usage) from None
    if content is not None and not isinstance(content, str):
        raise LLMHTTPError("malformed_response", response.status, finish_reason, usage)
    # an answer the token limit cut is never passed on, even when its JSON fits (D28, 13.11.2026)
    if not content or finish_reason == "length":
        raise LLMEmpty(finish_reason, response.status, finish_reason, usage)
    try:
        result = json.loads(content)
    except ValueError:
        raise LLMSchemaViolation("invalid_json", response.status, finish_reason, usage) from None
    keywords = sorted({error.validator for error in jsonschema.Draft202012Validator(schema).iter_errors(result)})
    if keywords:
        raise LLMSchemaViolation(",".join(keywords), response.status, finish_reason, usage)
    return result, finish_reason, usage
