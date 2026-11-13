"""The Groq adapter (D14, D28). No test opens a network connection; responses
come from recordings of real calls in tests/fixtures/groq/."""

import hashlib
import http.client
import io
import json
import urllib.error
from pathlib import Path

import jsonschema
import pytest

from stammdaten import llm
from stammdaten.llm import (LLM, GroqLLM, HttpResponse, LLMEmpty, LLMError, LLMHTTPError,
                            LLMSchemaViolation, build_request)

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


def test_the_body_carries_the_pinned_token_limit():
    # D28 amendment of 13.11.2026: Groq's default cut Kaiser's 57-header answer at 2,048
    assert llm.MAX_COMPLETION_TOKENS == 8192
    assert body_of(build_request(KEY, MESSAGES, SCHEMA))["max_completion_tokens"] == 8192


def test_a_smaller_token_limit_is_only_by_explicit_request():
    # the empty-response recording asks for 16 (D28)
    body = body_of(build_request(KEY, MESSAGES, SCHEMA, max_completion_tokens=16))
    assert body["max_completion_tokens"] == 16


def test_the_body_asks_for_no_streaming_and_no_tools():
    # Groq's structured outputs support neither
    body = body_of(build_request(KEY, MESSAGES, SCHEMA))
    assert set(body) == {"model", "messages", "temperature", "seed", "reasoning_effort", "response_format",
                         "max_completion_tokens"}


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


# --- replaying the recordings (D16, D28 amended)

RECORDINGS = Path(__file__).parent / "fixtures" / "groq"
REAL = ["valid", "schema_violation", "empty", "http_error"]
VARIANT = "schema_violation_400.modified"


def recording(name: str) -> dict:
    return json.loads((RECORDINGS / f"{name}.json").read_text(encoding="utf-8"))


def response_of(name: str) -> HttpResponse:
    rec = recording(name)["response"]
    return HttpResponse(status=rec["status"], headers=rec["headers"], body=rec["body"].encode("utf-8"))


def recorded_call(name: str) -> tuple[list[dict], dict]:
    body = recording(name)["request"]["body"]
    return body["messages"], body["response_format"]["json_schema"]["schema"]


class Replay:
    """A transport that answers every request with one recorded response."""

    def __init__(self, response: HttpResponse | Exception):
        self.response = response
        self.sent = []

    def __call__(self, request, timeout):
        self.sent.append((request, timeout))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture
def batch_store(store):
    store.open_batch("tester")
    return store


def call(store, transport, name="valid", prompt_version="test-prompt/1"):
    messages, schema = recorded_call(name if name != VARIANT else "empty")
    return GroqLLM(store, KEY, transport=transport).complete_json(
        prompt_version=prompt_version, messages=messages, schema=schema)


def llm_events(store) -> list[dict]:
    return [event.payload for event in store.stage_events() if event.stage == "llm_call"]


# the recordings themselves


@pytest.mark.parametrize("name", REAL + [VARIANT])
def test_every_recording_names_the_pinned_model(name):
    # a pin change fails here until the recordings are made again (D28)
    rec = recording(name)
    assert rec["model"] == llm.MODEL_ID
    assert rec["request"]["body"]["model"] == llm.MODEL_ID


@pytest.mark.parametrize("name", REAL + [VARIANT])
def test_no_recording_holds_a_key_or_request_headers(name):
    text = (RECORDINGS / f"{name}.json").read_text(encoding="utf-8")
    for marker in ("gsk_", "Bearer", "Authorization", "invalid-key-for-recording"):
        assert marker not in text


def test_the_four_real_recordings_are_there_and_only_the_variant_is_marked():
    names = {path.stem for path in RECORDINGS.glob("*.json")}
    assert names == set(REAL) | {VARIANT}
    assert all("modified" not in recording(name) for name in REAL)
    assert "Not a real response" in recording(VARIANT)["modified"]


@pytest.mark.parametrize("name", REAL)
def test_each_recorded_request_is_what_the_builder_sends_today(name):
    body = recording(name)["request"]["body"]
    rebuilt = build_request(
        KEY, body["messages"], body["response_format"]["json_schema"]["schema"],
        strict=body["response_format"]["json_schema"]["strict"],
        # a recording that sent no limit is older than the pinned one, so it fails here
        **({"max_completion_tokens": body["max_completion_tokens"]} if "max_completion_tokens" in body else {}))
    assert json.loads(rebuilt.body) == body
    assert hashlib.sha256(rebuilt.body).hexdigest() == recording(name)["request"]["sha256"]


# one outcome per recording


def test_a_valid_response_gives_the_parsed_object(batch_store):
    result = call(batch_store, Replay(response_of("valid")))
    assert {m["column"] for m in result["mappings"]} >= {"Art.-Nr.", "EAN", "Währung"}
    assert llm_events(batch_store)[0]["outcome"] == "valid"


def test_a_200_whose_content_breaks_the_schema_is_a_schema_violation(batch_store):
    with pytest.raises(LLMSchemaViolation) as caught:
        call(batch_store, Replay(response_of("schema_violation")), "schema_violation")
    # both failing keywords, sorted, so the cause is the same on every run
    assert caught.value.cause == "additionalProperties,required"


def test_a_400_with_a_failed_generation_is_a_schema_violation(batch_store):
    with pytest.raises(LLMSchemaViolation) as caught:
        call(batch_store, Replay(response_of(VARIANT)), VARIANT)
    assert caught.value.cause == "json_validate_failed"


def test_a_400_with_an_empty_failed_generation_is_an_empty_response(batch_store):
    with pytest.raises(LLMEmpty) as caught:
        call(batch_store, Replay(response_of("empty")), "empty")
    assert caught.value.cause == "json_validate_failed"


def test_a_401_is_an_http_error_with_its_status_and_code(batch_store):
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(response_of("http_error")), "http_error")
    assert caught.value.status == 401
    assert caught.value.cause == "invalid_api_key"


# shapes the recordings don't cover, built from the valid one


def valid_with(content=None, finish_reason=None) -> HttpResponse:
    body = json.loads(recording("valid")["response"]["body"])
    if content is not None:
        body["choices"][0]["message"]["content"] = content
    if finish_reason is not None:
        body["choices"][0]["finish_reason"] = finish_reason
    return HttpResponse(status=200, headers={}, body=json.dumps(body).encode("utf-8"))


def test_a_200_with_empty_content_is_an_empty_response_with_its_finish_reason(batch_store):
    with pytest.raises(LLMEmpty) as caught:
        call(batch_store, Replay(valid_with(content="", finish_reason="length")))
    assert caught.value.cause == "length"


def test_a_200_cut_off_by_the_token_limit_is_empty_even_when_its_json_fits(batch_store):
    # D28 amendment of 13.11.2026: Kaiser's first proposal was cut and still fit the schema
    with pytest.raises(LLMEmpty) as caught:
        call(batch_store, Replay(valid_with(finish_reason="length")))
    assert (caught.value.cause, caught.value.status, caught.value.finish_reason) == ("length", 200, "length")
    event = llm_events(batch_store)[0]
    assert (event["outcome"], event["cause"], event["finish_reason"]) == ("empty", "length", "length")


RECORDED_USAGE = {k: json.loads(recording("valid")["response"]["body"])["usage"][k]
                  for k in ("prompt_tokens", "completion_tokens", "total_tokens")}


# PR #89 review: a failed 200 still carries the tokens it spent; the length case is
# where they decide the limit (D28 amendment of 13.11.2026)
@pytest.mark.parametrize("content, finish_reason, error, cause", [
    (None, "length", LLMEmpty, "length"),  # cut, JSON still fits
    ("", "length", LLMEmpty, "length"),
    ("", "stop", LLMEmpty, "stop"),
    ("I can't help with that.", None, LLMSchemaViolation, "invalid_json"),
    ('{"other": 1}', None, LLMSchemaViolation, "additionalProperties,required"),
    (7, None, LLMHTTPError, "malformed_response"),
])
def test_a_failed_200_logs_the_usage_it_carried(batch_store, content, finish_reason, error, cause):
    with pytest.raises(error) as caught:
        call(batch_store, Replay(valid_with(content=content, finish_reason=finish_reason)))
    assert caught.value.cause == cause
    assert llm_events(batch_store)[0]["usage"] == RECORDED_USAGE


@pytest.mark.parametrize("name, error", [("empty", LLMEmpty), ("http_error", LLMHTTPError), (VARIANT, LLMSchemaViolation)])
def test_a_failure_with_no_choice_logs_no_usage(batch_store, name, error):
    # Groq's error bodies carry no usage
    with pytest.raises(error):
        call(batch_store, Replay(response_of(name)), name)
    assert llm_events(batch_store)[0]["usage"] is None


def test_the_adapter_sends_the_pinned_token_limit(batch_store):
    transport = Replay(response_of("valid"))
    call(batch_store, transport)
    [(request, _)] = transport.sent
    assert body_of(request)["max_completion_tokens"] == llm.MAX_COMPLETION_TOKENS


def test_a_200_whose_content_is_not_json_is_a_schema_violation(batch_store):
    with pytest.raises(LLMSchemaViolation) as caught:
        call(batch_store, Replay(valid_with(content="I can't help with that.")))
    assert caught.value.cause == "invalid_json"


def test_a_200_with_an_unreadable_body_is_an_http_error(batch_store):
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(HttpResponse(status=200, headers={}, body=b"<html>")))
    assert caught.value.status == 200
    assert caught.value.cause == "malformed_response"


def test_a_200_whose_json_has_no_choice_is_an_http_error(batch_store):
    body = json.dumps({"id": "chatcmpl-x", "choices": []}).encode()
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(HttpResponse(status=200, headers={}, body=body)))
    assert (caught.value.status, caught.value.cause) == (200, "malformed_response")


def test_the_log_holds_the_finish_reason_of_a_failure(batch_store):
    with pytest.raises(LLMEmpty):
        call(batch_store, Replay(valid_with(content="", finish_reason="length")))
    event = llm_events(batch_store)[0]
    assert (event["outcome"], event["cause"], event["finish_reason"]) == ("empty", "length", "length")


def test_a_400_of_another_kind_is_an_http_error(batch_store):
    body = json.dumps({"error": {"message": "x", "type": "invalid_request_error", "code": "model_not_found"}})
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(HttpResponse(status=400, headers={}, body=body.encode())))
    assert (caught.value.status, caught.value.cause) == (400, "model_not_found")


# one call, one request, one log event (D28: no retries)

OUTCOMES = [
    ("valid", None, "valid"),
    ("schema_violation", LLMSchemaViolation, "schema_violation"),
    (VARIANT, LLMSchemaViolation, "schema_violation"),
    ("empty", LLMEmpty, "empty"),
    ("http_error", LLMHTTPError, "http_error"),
]


@pytest.mark.parametrize("name, error, outcome", OUTCOMES)
def test_every_call_sends_once_and_logs_once(batch_store, name, error, outcome):
    transport = Replay(response_of(name))
    if error:
        with pytest.raises(error):
            call(batch_store, transport, name)
    else:
        call(batch_store, transport, name)
    assert len(transport.sent) == 1
    assert transport.sent[0][1] == llm.TIMEOUT_S
    events = llm_events(batch_store)
    assert len(events) == 1
    assert events[0]["outcome"] == outcome


# a call that was sent always leaves one event (PR #40 review): any exception, at any point after sending;
# one case per family a too-narrow except would miss: OSError, http.client.HTTPException, anything else


@pytest.mark.parametrize("error", [
    TimeoutError("timed out"), http.client.IncompleteRead(b""), RuntimeError("x"),
], ids=lambda e: type(e).__name__)
def test_any_transport_failure_is_one_logged_http_error(batch_store, error):
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(error))
    assert (caught.value.status, caught.value.cause) == (None, type(error).__name__)
    events = llm_events(batch_store)
    assert [(e["outcome"], e["cause"]) for e in events] == [("http_error", type(error).__name__)]


def test_a_failure_while_reading_the_response_is_one_logged_http_error_with_its_status(batch_store, monkeypatch):
    error = RuntimeError("x")

    def broken(response, schema):
        raise error

    monkeypatch.setattr(llm, "_interpret", broken)
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(response_of("valid")))
    assert (caught.value.status, caught.value.cause) == (200, type(error).__name__)
    events = llm_events(batch_store)
    assert [(e["outcome"], e["status"], e["cause"]) for e in events] == [("http_error", 200, type(error).__name__)]


# a falsy non-string too: it must not be taken for empty content
@pytest.mark.parametrize("content", [{"mappings": []}, 0], ids=["truthy", "falsy"])
def test_a_200_whose_content_is_not_a_string_is_a_malformed_response(batch_store, content):
    body = json.loads(recording("valid")["response"]["body"])
    body["choices"][0]["message"]["content"] = content
    with pytest.raises(LLMHTTPError) as caught:
        call(batch_store, Replay(HttpResponse(status=200, headers={}, body=json.dumps(body).encode())))
    assert (caught.value.status, caught.value.cause) == (200, "malformed_response")
    assert len(llm_events(batch_store)) == 1


# a truthy non-dict too: `usage or {}` passes None alone
@pytest.mark.parametrize("usage", [None, "x"])
def test_a_valid_answer_with_unreadable_usage_is_still_valid(batch_store, usage):
    body = json.loads(recording("valid")["response"]["body"])
    body["usage"] = usage
    call(batch_store, Replay(HttpResponse(status=200, headers={}, body=json.dumps(body).encode())))
    event = llm_events(batch_store)[0]
    assert event["outcome"] == "valid"
    assert event["usage"] == {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None}


def test_an_invalid_schema_is_refused_before_sending(batch_store):
    messages, _ = recorded_call("valid")
    transport = Replay(response_of("valid"))
    with pytest.raises(jsonschema.SchemaError):
        GroqLLM(batch_store, KEY, transport=transport).complete_json(
            prompt_version="p/1", messages=messages, schema={"type": 12})
    assert transport.sent == []
    assert llm_events(batch_store) == []


def test_the_log_event_names_the_model_prompt_version_and_request(batch_store):
    transport = Replay(response_of("valid"))
    call(batch_store, transport, prompt_version="column-mapping/3")
    event = llm_events(batch_store)[0]
    request = transport.sent[0][0]
    usage = json.loads(recording("valid")["response"]["body"])["usage"]
    assert event["model"] == llm.MODEL_ID
    assert event["prompt_version"] == "column-mapping/3"
    assert event["request_sha256"] == hashlib.sha256(request.body).hexdigest()
    assert event["status"] == 200
    assert event["finish_reason"] == "stop"
    assert event["request_id"] == recording("valid")["response"]["headers"]["x-request-id"]
    assert event["usage"] == {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")}


@pytest.mark.parametrize("name, error, outcome", OUTCOMES)
def test_the_log_holds_no_key_and_no_prompt_or_response_text(batch_store, name, error, outcome):
    try:
        call(batch_store, Replay(response_of(name)), name)
    except LLMError:
        pass
    logged = json.dumps(llm_events(batch_store), ensure_ascii=False)
    assert KEY not in logged
    for text in ("Art.-Nr.", "Währung", "supplier_article_number", "We need", "column header"):
        assert text not in logged


def test_the_log_holds_the_cause_of_a_failure(batch_store):
    with pytest.raises(LLMEmpty):
        call(batch_store, Replay(response_of("empty")), "empty")
    assert llm_events(batch_store)[0]["cause"] == "json_validate_failed"


@pytest.mark.parametrize("prompt_version", ["", "  ", None])
def test_a_call_without_a_prompt_version_is_refused_before_sending(batch_store, prompt_version):
    transport = Replay(response_of("valid"))
    with pytest.raises(ValueError, match="prompt version"):
        call(batch_store, transport, prompt_version=prompt_version)
    assert transport.sent == []


def test_a_call_outside_an_open_batch_is_refused_before_sending(store):
    transport = Replay(response_of("valid"))
    with pytest.raises(RuntimeError, match="batch"):
        call(store, transport)
    assert transport.sent == []
    assert store.stage_events() == []


def test_a_missing_key_is_refused_before_sending(batch_store):
    transport = Replay(response_of("valid"))
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        GroqLLM(batch_store, "", transport=transport)
    assert transport.sent == []


# the urllib transport, with urlopen replaced: no network


class FakeOpened(io.BytesIO):
    status = 200
    headers = {"Content-Type": "application/json", "x-request-id": "req_fake"}


def test_the_transport_sends_the_request_as_built(monkeypatch):
    seen = {}

    def urlopen(http, timeout):
        seen.update(url=http.full_url, method=http.get_method(), body=http.data, timeout=timeout,
                    auth=http.get_header("Authorization"))
        return FakeOpened(b'{"ok": true}')

    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen)
    request = build_request(KEY, MESSAGES, SCHEMA)
    response = llm.urllib_transport(request, 7)
    assert seen == {"url": llm.ENDPOINT, "method": "POST", "body": request.body, "timeout": 7,
                    "auth": f"Bearer {KEY}"}
    assert (response.status, response.body) == (200, b'{"ok": true}')
    assert response.headers["x-request-id"] == "req_fake"


def test_the_transport_returns_an_http_error_status_as_a_response(monkeypatch):
    body = recording("http_error")["response"]["body"].encode("utf-8")

    def urlopen(http, timeout):
        raise urllib.error.HTTPError(http.full_url, 401, "Unauthorized", {"x-request-id": "req_401"},
                                     io.BytesIO(body))

    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen)
    response = llm.urllib_transport(build_request(KEY, MESSAGES, SCHEMA), 7)
    assert (response.status, response.body) == (401, body)
    assert response.headers == {"x-request-id": "req_401"}


def test_the_transport_lets_a_connection_failure_through(monkeypatch):
    def urlopen(http, timeout):
        raise urllib.error.URLError("no route")

    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen)
    with pytest.raises(OSError):
        llm.urllib_transport(build_request(KEY, MESSAGES, SCHEMA), 7)


def test_the_adapter_satisfies_the_interface_pipeline_tests_fake(batch_store):
    assert isinstance(GroqLLM(batch_store, KEY, transport=Replay(response_of("valid"))), LLM)


# --- the key (D28, D29): GROQ_API_KEY first, then the gitignored .env file


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    return tmp_path / "test.env"


def test_the_environment_variable_comes_before_the_file(env_file, monkeypatch):
    env_file.write_text("GROQ_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("GROQ_API_KEY", "from-environment")
    assert llm.load_key(env_file) == "from-environment"


def test_an_empty_environment_variable_falls_back_to_the_file(env_file, monkeypatch):
    env_file.write_text("GROQ_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert llm.load_key(env_file) == "from-file"


def test_the_file_line_is_found_among_others_and_unquoted(env_file):
    env_file.write_text('OTHER=x\nGROQ_API_KEY_OLD=old\n GROQ_API_KEY = "from-file"\n', encoding="utf-8")
    assert llm.load_key(env_file) == "from-file"


def test_no_variable_and_no_file_give_no_key(env_file):
    assert llm.load_key(env_file) is None
