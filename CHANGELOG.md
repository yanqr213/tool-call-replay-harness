# Changelog

## 0.3.0 - 2026-06-09

- Added `tcrh redact` for writing sanitized JSON/JSONL transcript copies and redaction summaries.
- Added `--check` redaction mode for CI guards that fail when raw transcripts contain sensitive values.
- Added `tcrh inspect --redact` for safe normalized transcript debugging.
- Added `tcrh scaffold --redact`, which generates a redacted transcript, `redaction-report.json`, strict fixtures, config, and README from sanitized data.
- Added stable recursive redaction for sensitive field names, Authorization headers, common token patterns, emails, private URLs, URL userinfo, and sensitive public URL query parameters.
- Exported redaction helpers in the Python API.
- Added redaction examples, CI smoke coverage, and tests for safe scaffold replayability.

## 0.2.0 - 2026-06-09

- Added `tcrh scaffold` to generate replay contracts from existing JSON/JSONL tool-call transcripts.
- Generated contracts now include `config.json`, strict `fixtures.json`, a local README, report paths, tool order, counts, retry, error, budget, and basic field-type assertions.
- Exposed `scaffold_from_transcript()` in the Python API.
- Added CI smoke coverage for scaffolded replay contracts.
- Updated GitHub Actions to `actions/checkout@v5` and `actions/setup-python@v6`.

## 0.1.0 - 2026-06-08

- Initial public release.
- Added JSON/JSONL transcript normalization.
- Added fixture matching, assertion checks, Markdown/JSON/JUnit reports, CLI commands, examples, and CI.
