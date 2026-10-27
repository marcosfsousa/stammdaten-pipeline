"""The Groq adapter (D14, D28): the only module on the LLM side of the package.
One hosted model behind a thin interface; no deterministic module imports it
(rule 2)."""

import json
import urllib.request
from dataclasses import dataclass, field

MODEL_ID = "openai/gpt-oss-20b"
SEED = 14
REASONING_EFFORT = "medium"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
USER_AGENT = "stammdaten-pipeline/0.1"


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    body: bytes
    headers: dict[str, str] = field(repr=False)


def build_request(api_key: str | None, messages: list[dict], schema: dict, *,
                  strict: bool = True, max_completion_tokens: int | None = None) -> HttpRequest:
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
    }
    if max_completion_tokens is not None:
        body["max_completion_tokens"] = max_completion_tokens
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
