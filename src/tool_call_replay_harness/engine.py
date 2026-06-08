"""Replay orchestration."""

from pathlib import Path
from typing import Any, Dict, Optional

from .assertions import evaluate_assertions
from .config import DEFAULT_CONFIG, load_config, validate_config
from .fixtures import load_fixtures
from .models import ReplayResult, ReplayStats
from .transcript import load_transcript


class ReplayHarness:
    """Run transcript replay against fixtures and assertion rules."""

    def __init__(self, config: Dict[str, Any]):
        merged = dict(DEFAULT_CONFIG)
        merged.update(config)
        validate_config(merged)
        self.config = merged

    def run(self) -> ReplayResult:
        transcript = self.config.get("transcript")
        if not transcript:
            raise ValueError("transcript path is required")
        calls = load_transcript(transcript)
        fixture_set = load_fixtures(self.config.get("fixtures"))
        findings = []
        for call in calls:
            findings.extend(fixture_set.validate_call(call))
        findings.extend(fixture_set.unused_findings())
        findings.extend(evaluate_assertions(calls, self.config.get("assertions", {})))
        stats = compute_stats(calls)
        return ReplayResult(
            name=self.config.get("name", "tool-call-replay"),
            passed=not findings,
            findings=findings,
            stats=stats,
        )


def run_from_config(path: str, overrides: Optional[Dict[str, Any]] = None) -> ReplayResult:
    config = load_config(path)
    if overrides:
        config.update({key: value for key, value in overrides.items() if value is not None})
    return ReplayHarness(config).run()


def compute_stats(calls) -> ReplayStats:
    stats = ReplayStats()
    stats.total_calls = len(calls)
    stats.failed_calls = sum(1 for call in calls if call.failed)
    stats.duration_ms = sum(call.duration_ms or 0 for call in calls)
    seen = {}
    for call in calls:
        stats.by_tool[call.tool] = stats.by_tool.get(call.tool, 0) + 1
        key = (call.tool, call.metadata.get("retry_group") or call.metadata.get("operation_id") or call.id)
        if key in seen or call.attempt > 1:
            stats.retries_by_tool[call.tool] = stats.retries_by_tool.get(call.tool, 0) + 1
        seen[key] = True
    return stats


def config_from_args(name: str, transcript: str, fixtures: Optional[str], assertions_path: Optional[str]) -> Dict[str, Any]:
    assertions: Dict[str, Any] = {}
    if assertions_path:
        import json

        p = Path(assertions_path)
        data = json.loads(p.read_text(encoding="utf-8"))
        assertions = data.get("assertions", data) if isinstance(data, dict) else {}
    return {
        "name": name,
        "transcript": transcript,
        "fixtures": fixtures,
        "assertions": assertions,
    }
