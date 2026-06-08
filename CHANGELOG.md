# Changelog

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
