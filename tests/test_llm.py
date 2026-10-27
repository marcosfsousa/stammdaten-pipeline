"""The Groq adapter (D14, D28). No test opens a network connection; responses
come from recordings of real calls in tests/fixtures/groq/."""

import json

import pytest

from stammdaten import llm
from stammdaten.llm import build_request

KEY = "test-key-not-a-real-one"
MESSAGES = [
    {"role": "system", "content": "Map each column header to one field."},
    {"role": "user", "content": "Headers: Art.-Nr., EAN, Kurztext"},
]
SCHEMA = {
    "type": "object",
    "properties": {"field": {"type": "string"}},
    "required": ["field"],
    "additionalProperties": False,
}


def body_of(request) -> dict:
    return json.loads(request.body.decode("utf-8"))


# --- the request (D28: pinned model, temperature 0, fixed seed, reasoning_effort, strict schema)


def test_the_pinned_model_is_the_one_d28_names():
    assert llm.MODEL_ID == "openai/gpt-oss-20b"


def test_the_request_posts_to_groqs_chat_completions_endpoint():
    request = build_request(KEY, MESSAGES, SCHEMA)
    assert request.method == "POST"
    assert request.url == "https://api.groq.com/openai/v1/chat/completions"


def test_the_body_carries_the_pinned_call_parameters():
    body = body_of(build_request(KEY, MESSAGES, SCHEMA))
    assert body["model"] == llm.MODEL_ID
    assert body["temperature"] == 0
    assert body["seed"] == llm.SEED
    assert isinstance(llm.SEED, int)
    assert body["reasoning_effort"] == "medium"
    assert body["messages"] == MESSAGES


def test_the_body_asks_for_strict_json_schema_output():
    body = body_of(build_request(KEY, MESSAGES, SCHEMA))
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "response", "schema": SCHEMA, "strict": True},
    }


def test_best_effort_mode_is_only_by_explicit_request():
    # the schema-violation recording needs strict: false (D28)
    body = body_of(build_request(KEY, MESSAGES, SCHEMA, strict=False))
    assert body["response_format"]["json_schema"]["strict"] is False


def test_the_body_has_no_token_limit_unless_asked():
    assert "max_completion_tokens" not in body_of(build_request(KEY, MESSAGES, SCHEMA))
    body = body_of(build_request(KEY, MESSAGES, SCHEMA, max_completion_tokens=16))
    assert body["max_completion_tokens"] == 16


def test_the_body_asks_for_no_streaming_and_no_tools():
    # Groq's structured outputs support neither
    body = body_of(build_request(KEY, MESSAGES, SCHEMA))
    assert set(body) == {"model", "messages", "temperature", "seed", "reasoning_effort", "response_format"}


# --- the key goes in one header and nowhere else


def test_the_key_is_sent_as_a_bearer_token():
    request = build_request(KEY, MESSAGES, SCHEMA)
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert request.headers["Content-Type"] == "application/json"


def test_the_request_names_its_client():
    # Groq's edge refuses urllib's default User-Agent on some routes
    assert build_request(KEY, MESSAGES, SCHEMA).headers["User-Agent"].startswith("stammdaten-pipeline/")


def test_the_key_is_not_in_the_body():
    assert KEY.encode() not in build_request(KEY, MESSAGES, SCHEMA).body


def test_the_key_is_not_in_the_requests_repr():
    assert KEY not in repr(build_request(KEY, MESSAGES, SCHEMA))


@pytest.mark.parametrize("key", ["", "   ", None])
def test_a_missing_key_is_refused(key):
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        build_request(key, MESSAGES, SCHEMA)


# --- the body is byte-stable, so its SHA-256 identifies the call in the log


def test_the_same_call_gives_the_same_bytes():
    assert build_request(KEY, MESSAGES, SCHEMA).body == build_request(KEY, MESSAGES, SCHEMA).body


def test_the_key_does_not_change_the_body():
    assert build_request(KEY, MESSAGES, SCHEMA).body == build_request("another-key", MESSAGES, SCHEMA).body


def test_the_body_is_utf8_and_keeps_umlauts_readable():
    messages = [{"role": "user", "content": "Währung, Gewicht kg"}]
    assert "Währung".encode("utf-8") in build_request(KEY, messages, SCHEMA).body
