"""Small data models used by the harness."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


JsonObject = Dict[str, Any]


@dataclass
class ToolCall:
    """A normalized tool call from a JSON or JSONL transcript."""

    id: str
    tool: str
    input: JsonObject = field(default_factory=dict)
    output: Any = None
    error: Optional[Any] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    duration_ms: Optional[float] = None
    attempt: int = 1
    metadata: JsonObject = field(default_factory=dict)
    index: int = 0

    @property
    def failed(self) -> bool:
        return self.error not in (None, "", False)

    def to_dict(self) -> JsonObject:
        return {
            "id": self.id,
            "tool": self.tool,
            "input": self.input,
            "output": self.output,
            "error": self.error,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": self.duration_ms,
            "attempt": self.attempt,
            "metadata": self.metadata,
            "index": self.index,
        }


@dataclass
class Finding:
    """A single assertion outcome."""

    code: str
    message: str
    severity: str = "error"
    call_id: Optional[str] = None
    tool: Optional[str] = None
    index: Optional[int] = None
    details: JsonObject = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.severity == "pass"

    def to_dict(self) -> JsonObject:
        data = {
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
            "call_id": self.call_id,
            "tool": self.tool,
            "index": self.index,
            "details": self.details,
        }
        return {key: value for key, value in data.items() if value not in (None, {})}


@dataclass
class ReplayStats:
    """Aggregated transcript statistics."""

    total_calls: int = 0
    failed_calls: int = 0
    duration_ms: float = 0
    by_tool: Dict[str, int] = field(default_factory=dict)
    retries_by_tool: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> JsonObject:
        return {
            "total_calls": self.total_calls,
            "failed_calls": self.failed_calls,
            "duration_ms": self.duration_ms,
            "by_tool": dict(self.by_tool),
            "retries_by_tool": dict(self.retries_by_tool),
        }


@dataclass
class ReplayResult:
    """Top-level replay result."""

    name: str
    passed: bool
    findings: List[Finding]
    stats: ReplayStats

    @property
    def exit_code(self) -> int:
        return 0 if self.passed else 1

    def to_dict(self) -> JsonObject:
        return {
            "name": self.name,
            "passed": self.passed,
            "exit_code": self.exit_code,
            "stats": self.stats.to_dict(),
            "findings": [finding.to_dict() for finding in self.findings],
        }
