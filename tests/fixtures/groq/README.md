# Recorded Groq responses

One real response per case, recorded by `scripts/record_groq.py` (D16, D28). The adapter's tests replay them; no test calls Groq.

| File | Case | How it is provoked |
|---|---|---|
| `valid.json` | a response that fits the schema | strict JSON-schema mode |
| `schema_violation.json` | a response that doesn't fit the schema | best-effort mode (`strict: false`), with a prompt asking for keys the schema forbids; Groq passed it through as a 200 |
| `empty.json` | an empty or cut-off response | `max_completion_tokens` of 16; gpt-oss spends it on reasoning, and Groq answers with 400 `json_validate_failed` and an empty `failed_generation` |
| `http_error.json` | an HTTP error | a deliberately invalid key, giving 401 |

**One file is not a real response.** `schema_violation_400.modified.json` is a copy of `empty.json` whose `failed_generation` holds the content of `schema_violation.json`: the 400 `json_validate_failed` with a non-empty `failed_generation` that Groq's docs describe for a schema violation, which Groq has not sent us (D28 amendment). Its `modified` key says so. The recording script rebuilds it after every run.

Each file keeps the request body and its SHA-256, the response status, the `content-type` and `x-request-id` response headers, and the response body as Groq sent it. Request headers are never kept, so the key is never in a recording. The prompts hold only B's synthetic column headers (D17).

## Re-recording

Re-record all four whenever `MODEL_ID` in `src/stammdaten/llm.py` changes; a test fails until the recordings name the new pin. Re-record a single case when its prompt or schema changes, and all of them when a call parameter in `build_request` changes (e.g. the completion-token limit, D28 amendment of 13.11.2026); `test_each_recorded_request_is_what_the_builder_sends_today` fails until they are.

1. Put the key in `.env` at the repo root (`GROQ_API_KEY=...`; the file is gitignored), or set `GROQ_API_KEY` in the shell.
2. Run `python scripts/record_groq.py`, or `python scripts/record_groq.py --only <case>`.
3. A case whose response doesn't show what it is for is reported and not saved, and the script exits 1. The model's answers vary, so a second run can succeed; if the schema-violation case keeps fitting the schema, change `VIOLATION_MESSAGES` in the script.
4. Read each new file before committing it: no key, no client data, and the case it claims to show.
5. Run the test suite. The adapter's tests replay the new files.
