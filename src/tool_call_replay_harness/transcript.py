"""Transcript loading and normalization."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .errors import TranscriptError
from .models import ToolCall


TOOL_KEYS = ("tool", "name", "tool_name", "function", "server_tool", "mcp_tool")
INPUT_KEYS = ("input", "arguments", "args", "parameters", "request")
OUTPUT_KEYS = ("output", "result", "response", "content")
ERROR_KEYS = ("error", "exception", "failure")


def load_transcript(path: str) -> List[ToolCall]:
    """Load a JSON or JSONL transcript."""

    p = Path(path)
    if not p.exists():
        raise TranscriptError(f"transcript not found: {path}")
    text = p.read_text(encoding="utf-8")
    if not text.strip():
        raise TranscriptError("transcript is empty")
    if p.suffix.lower() == ".jsonl":
        records = _load_jsonl(text)
    else:
        records = _extract_records(json.loads(text))
    calls = [call for call in (_normalize(record, i) for i, record in enumerate(records)) if call]
    if not calls:
        raise TranscriptError("no tool calls found in transcript")
    return calls


def _load_jsonl(text: str) -> List[Dict[str, Any]]:
    records = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise TranscriptError(f"invalid JSONL on line {line_no}: {exc}") from exc
        if not isinstance(record, dict):
            raise TranscriptError(f"JSONL line {line_no} must be an object")
        records.append(record)
    return records


def _extract_records(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        return _objects(data)
    if not isinstance(data, dict):
        raise TranscriptError("transcript JSON must be an object or array")
    for key in ("tool_calls", "calls", "events", "transcript"):
        if key in data:
            return _objects(data[key])
    if any(key in data for key in TOOL_KEYS):
        return [data]
    raise TranscriptError("transcript object must include calls, tool_calls, events, or a tool record")


def _objects(value: Any) -> List[Dict[str, Any]]:
    if not isinstance(value, list):
        raise TranscriptError("transcript records must be an array")
    for i, item in enumerate(value):
        if not isinstance(item, dict):
            raise TranscriptError(f"transcript record {i} must be an object")
    return value


def _normalize(record: Dict[str, Any], index: int) -> Optional[ToolCall]:
    tool = _first(record, TOOL_KEYS)
    if tool is None and isinstance(record.get("function"), dict):
        tool = record["function"].get("name")
    if tool is None:
        nested = record.get("tool_call") or record.get("call")
        if isinstance(nested, dict):
            merged = dict(nested)
            for key, value in record.items():
                merged.setdefault(key, value)
            return _normalize(merged, index)
    if tool is None:
        return None
    input_value = _first(record, INPUT_KEYS, {})
    if isinstance(input_value, str):
        try:
            input_value = json.loads(input_value)
        except json.JSONDecodeError:
            input_value = {"value": input_value}
    if input_value is None:
        input_value = {}
    if not isinstance(input_value, dict):
        input_value = {"value": input_value}
    call_id = str(record.get("id") or record.get("call_id") or record.get("tool_call_id") or f"call-{index + 1}")
    started_at = record.get("started_at") or record.get("start_time") or record.get("created_at")
    ended_at = record.get("ended_at") or record.get("end_time") or record.get("completed_at")
    duration_ms = _duration(record, started_at, ended_at)
    return ToolCall(
        id=call_id,
        tool=str(tool),
        input=input_value,
        output=_first(record, OUTPUT_KEYS),
        error=_first(record, ERROR_KEYS),
        started_at=started_at,
        ended_at=ended_at,
        duration_ms=duration_ms,
        attempt=int(record.get("attempt") or record.get("retry") or 1),
        metadata={k: v for k, v in record.items() if k not in _known_keys()},
        index=index,
    )


def _first(record: Dict[str, Any], keys: Iterable[str], default: Any = None) -> Any:
    for key in keys:
        if key in record:
            return record[key]
    return default


def _known_keys() -> set:
    return set(TOOL_KEYS + INPUT_KEYS + OUTPUT_KEYS + ERROR_KEYS) | {
        "id",
        "call_id",
        "tool_call_id",
        "started_at",
        "start_time",
        "created_at",
        "ended_at",
        "end_time",
        "completed_at",
        "duration_ms",
        "duration",
        "latency_ms",
        "attempt",
        "retry",
        "tool_call",
        "call",
    }


def _duration(record: Dict[str, Any], started_at: Optional[str], ended_at: Optional[str]) -> Optional[float]:
    for key in ("duration_ms", "latency_ms"):
        if key in record and record[key] is not None:
            return float(record[key])
    if "duration" in record and record["duration"] is not None:
        return float(record["duration"]) * 1000
    if started_at and ended_at:
        start = _parse_time(started_at)
        end = _parse_time(ended_at)
        if start and end:
            return max(0.0, (end - start).total_seconds() * 1000)
    return None


def _parse_time(value: str) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    candidate = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        return None
