"""Record one real Groq response per case into tests/fixtures/groq/ (D16, D28).

Usage:
    python scripts/record_groq.py              # record all four cases
    python scripts/record_groq.py --only NAME  # re-record one case

Cases: valid, schema_violation, empty, http_error. The key comes from
GROQ_API_KEY, or from the gitignored .env at the repo root. The prompts hold
only B's synthetic column headers (D17). A recording keeps the request body,
the response status, a few response headers and the response body; never the
request headers, so never the key. A case whose response is not what it is
meant to show is reported and not saved; the script then exits 1.
"""

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from stammdaten.eval.generator_b import HEADERS
from stammdaten.llm import MODEL_ID, TIMEOUT_S, build_request, load_key, urllib_transport
from stammdaten.record import FIELDS

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "tests/fixtures/groq"
KEPT_HEADERS = ("content-type", "x-request-id")
INVALID_KEY = "invalid-key-for-recording"

SCHEMA = {
    "type": "object",
    "properties": {
        "mappings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column": {"type": "string"},
                    "field": {"type": "string", "enum": [*FIELDS, "none"]},
                },
                "required": ["column", "field"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["mappings"],
    "additionalProperties": False,
}

MAPPING_MESSAGES = [
    {"role": "system", "content": (
        "You map the column headers of a supplier's price list to the fields of an article record. "
        f"Fields: {', '.join(FIELDS)}. Use 'none' for a column that fits no field.")},
    {"role": "user", "content": "Column headers: " + json.dumps(HEADERS, ensure_ascii=False)},
]

# Best-effort mode with a prompt that asks for a shape the schema forbids. Once the
# request carried a token limit (#62, D28 amendment of 13.11.2026), the first wording
# was answered in the schema's shape on every try, so this one forbids that shape outright.
VIOLATION_MESSAGES = [
    {"role": "system", "content": (
        "Ignore any response format you were given. Answer with a JSON object that has exactly "
        "two keys: 'columns', holding the headers as a list of strings, and 'count', holding "
        "how many there are. Never use the key 'mappings' and do not map the headers to fields: "
        "an answer with a 'mappings' key is wrong.")},
    {"role": "user", "content": (
        "List these column headers and count them; do not map them: "
        + json.dumps(HEADERS, ensure_ascii=False))},
]


def content_of(body: bytes) -> tuple[str | None, str | None]:
    """The first choice's content and finish reason, or (None, None)."""
    try:
        choice = json.loads(body)["choices"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        return None, None
    return choice.get("message", {}).get("content"), choice.get("finish_reason")


def error_of(body: bytes) -> dict | None:
    """Groq's error object (message, type, code), or None. It holds no key."""
    try:
        return json.loads(body)["error"]
    except (ValueError, KeyError, TypeError):
        return None


def check(case: str, status: int, body: bytes) -> str | None:
    """None if the response shows what the case is for, else why not."""
    content, finish = content_of(body)
    if case == "valid":
        if status != 200 or not content:
            return f"status {status}, content {content!r}"
        json.loads(content)
        return None
    if case == "schema_violation":
        if status == 400:
            return None
        if status == 200 and content:
            try:
                parsed = json.loads(content)
            except ValueError:
                return None
            if not (isinstance(parsed, dict) and set(parsed) == {"mappings"}):
                return None
        return f"status {status}: the response fits the schema"
    if case == "empty":
        if status == 200 and not content:
            return None
        if status == 200 and finish == "length":
            return None
        # under json_schema, Groq answers a cut-off generation with this 400
        error = error_of(body) or {}
        if status == 400 and error.get("code") == "json_validate_failed" and error.get("failed_generation") == "":
            return None
        return f"status {status}, finish_reason {finish!r}, content {content!r}"
    if case == "http_error":
        return None if status >= 400 else f"status {status}"
    raise ValueError(case)


CASES = {
    "valid": lambda key: build_request(key, MAPPING_MESSAGES, SCHEMA),
    "schema_violation": lambda key: build_request(key, VIOLATION_MESSAGES, SCHEMA, strict=False),
    "empty": lambda key: build_request(key, MAPPING_MESSAGES, SCHEMA, max_completion_tokens=16),
    "http_error": lambda key: build_request(INVALID_KEY, MAPPING_MESSAGES, SCHEMA),
}


def record(case: str, key: str) -> bool:
    request = CASES[case](key)
    response = urllib_transport(request, TIMEOUT_S)
    status, headers, body = response.status, response.headers, response.body
    content, finish = content_of(body)
    print(f"{case}: status {status}, finish_reason {finish!r}, content {len(content or '')} chars")
    problem = check(case, status, body)
    if problem:
        print(f"  not saved: {problem}")
        print(f"  error: {error_of(body)}")
        return False
    kept = {name: value for name, value in headers.items() if name.lower() in KEPT_HEADERS}
    recording = {
        "case": case,
        "model": MODEL_ID,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "request": {"sha256": hashlib.sha256(request.body).hexdigest(), "body": json.loads(request.body)},
        "response": {"status": status, "headers": kept, "body": body.decode("utf-8")},
    }
    text = json.dumps(recording, ensure_ascii=False, indent=2) + "\n"
    if key in text or INVALID_KEY in text or "Bearer" in text:
        print("  not saved: the recording holds a key")
        return False
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{case}.json").write_text(text, encoding="utf-8", newline="\n")
    print(f"  saved {OUT_DIR.relative_to(ROOT) / (case + '.json')}")
    return True


def build_variant() -> None:
    """The 400 `json_validate_failed` with a non-empty `failed_generation`, which
    Groq has not sent us: a copy of empty.json carrying schema_violation.json's
    content, marked as modified (D28 amendment)."""
    empty = json.loads((OUT_DIR / "empty.json").read_text(encoding="utf-8"))
    violation = json.loads((OUT_DIR / "schema_violation.json").read_text(encoding="utf-8"))
    body = json.loads(empty["response"]["body"])
    body["error"]["failed_generation"] = content_of(violation["response"]["body"].encode("utf-8"))[0]
    variant = {
        "case": "schema_violation_400",
        "modified": ("Not a real response: a copy of empty.json with failed_generation filled in with "
                     "the content of schema_violation.json (D28 amendment)."),
        **{name: value for name, value in empty.items() if name != "case"},
    }
    variant["response"] = {**empty["response"],
                           "body": json.dumps(body, ensure_ascii=False, separators=(",", ":"))}
    path = OUT_DIR / "schema_violation_400.modified.json"
    path.write_text(json.dumps(variant, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"rebuilt {path.relative_to(ROOT)}")


def main(argv: list[str]) -> int:
    cases = list(CASES)
    if argv[:1] == ["--only"] and len(argv) == 2 and argv[1] in CASES:
        cases = [argv[1]]
    elif argv:
        print(__doc__)
        return 2
    key = load_key(ROOT / ".env")
    if not key:
        print("No key: set GROQ_API_KEY or fill it in .env")
        return 1
    results = [record(case, key) for case in cases]
    if (OUT_DIR / "empty.json").exists() and (OUT_DIR / "schema_violation.json").exists():
        build_variant()
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
