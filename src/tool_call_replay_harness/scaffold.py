"""Generate replay contracts from existing transcripts."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from .models import ToolCall
from .transcript import load_transcript


def scaffold_from_transcript(transcript_path: str, output_dir: str, name: str = "tool-call-replay") -> Dict[str, str]:
    """Create config, fixture and README files for a transcript replay contract."""

    calls = load_transcript(transcript_path)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    transcript = Path(transcript_path)
    fixture_path = out / "fixtures.json"
    config_path = out / "config.json"
    readme_path = out / "README.md"
    config = _build_config(name, transcript, fixture_path, calls)
    fixture = _build_fixtures(calls)
    fixture_path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    readme_path.write_text(_render_readme(name, transcript, calls), encoding="utf-8")
    return {
        "config": str(config_path),
        "fixtures": str(fixture_path),
        "readme": str(readme_path),
    }


def _build_config(name: str, transcript: Path, fixture_path: Path, calls: List[ToolCall]) -> Dict[str, Any]:
    tools = [call.tool for call in calls]
    counts = Counter(tools)
    duration_ms = sum(call.duration_ms or 0 for call in calls)
    failed = [call for call in calls if call.failed]
    assertions: Dict[str, Any] = {
        "order": {"mode": "exact", "sequence": tools},
        "required_tools": sorted(counts),
        "counts": {tool: {"eq": count} for tool, count in sorted(counts.items())},
        "budget": {
            "max_calls": len(calls),
            "max_duration_ms": duration_ms,
            "per_tool": {
                tool: {
                    "max_calls": count,
                    "max_duration_ms": sum(call.duration_ms or 0 for call in calls if call.tool == tool),
                }
                for tool, count in sorted(counts.items())
            },
        },
        "errors": {"allow": bool(failed), "max": len(failed)},
        "retries": {
            "max_attempts": max((call.attempt for call in calls), default=1),
            "require_retry_after_error": bool(_has_recovered_error(calls)),
        },
        "contracts": _build_contracts(calls),
    }
    return {
        "name": name,
        "transcript": _relative_or_absolute(transcript, fixture_path.parent),
        "fixtures": fixture_path.name,
        "assertions": assertions,
        "reports": {
            "json": "reports/replay.json",
            "markdown": "reports/replay.md",
            "junit": "reports/replay.junit.xml",
        },
    }


def _build_fixtures(calls: List[ToolCall]) -> Dict[str, Any]:
    responses: List[Dict[str, Any]] = []
    seen: Dict[str, Dict[str, Any]] = {}
    for call in calls:
        item: Dict[str, Any] = {
            "tool": call.tool,
            "input": call.input,
        }
        if call.output is not None:
            item["output"] = call.output
        if call.error not in (None, "", False):
            item["error"] = call.error
        key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if key in seen:
            seen[key]["times"] = int(seen[key].get("times", 1)) + 1
        else:
            seen[key] = item
            responses.append(item)
    return {"strict": True, "responses": responses}


def _build_contracts(calls: List[ToolCall]) -> List[Dict[str, Any]]:
    contracts = []
    seen = set()
    for call in calls:
        if call.tool in seen:
            continue
        seen.add(call.tool)
        contract: Dict[str, Any] = {"tool": call.tool, "required": True}
        input_types = _top_level_types(call.input)
        if input_types:
            contract["input_types"] = input_types
        output_types = _top_level_types(call.output)
        if output_types:
            contract["output_types"] = output_types
        contracts.append(contract)
    return contracts


def _top_level_types(value: Any) -> Dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {key: _json_type(item) for key, item in sorted(value.items())}


def _json_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return "string"


def _has_recovered_error(calls: List[ToolCall]) -> bool:
    for index, call in enumerate(calls[:-1]):
        if call.failed and any(candidate.tool == call.tool and not candidate.failed for candidate in calls[index + 1 :]):
            return True
    return False


def _relative_or_absolute(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _render_readme(name: str, transcript: Path, calls: List[ToolCall]) -> str:
    tools = Counter(call.tool for call in calls)
    lines = [
        f"# {name}",
        "",
        "Generated by `tcrh scaffold` from an existing AI agent tool-call transcript.",
        "",
        "## Run",
        "",
        "```bash",
        "tcrh run -c config.json",
        "```",
        "",
        "## Files",
        "",
        "- `config.json`: replay assertions, report paths, and transcript/fixture references.",
        "- `fixtures.json`: strict mock expectations generated from the transcript.",
        "- `reports/`: JSON, Markdown, and JUnit outputs produced by `tcrh run`.",
        "",
        "## Source Transcript",
        "",
        f"- `{transcript}`",
        "",
        "## Tool Counts",
        "",
    ]
    lines.extend(f"- `{tool}`: {count}" for tool, count in sorted(tools.items()))
    lines.extend(
        [
            "",
            "## CI Snippet",
            "",
            "```yaml",
            "- run: python -m pip install .",
            "- run: tcrh run -c replay/config.json --no-summary",
            "```",
            "",
        ]
    )
    return "\n".join(lines)
