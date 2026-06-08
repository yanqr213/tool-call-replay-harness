"""Fixture mock loading and matching."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .errors import FixtureError
from .jsonutil import contains_value
from .models import Finding, ToolCall


@dataclass
class MockResponse:
    tool: str
    input: Optional[Dict[str, Any]] = None
    input_contains: Optional[Dict[str, Any]] = None
    output: Any = None
    output_contains: Any = None
    error: Any = None
    times: int = 1
    used: int = 0

    def matches(self, call: ToolCall) -> bool:
        if self.tool != call.tool:
            return False
        if self.input is not None and self.input != call.input:
            return False
        if self.input_contains is not None and not contains_value(call.input, self.input_contains):
            return False
        return self.used < self.times


@dataclass
class FixtureSet:
    responses: List[MockResponse] = field(default_factory=list)
    strict: bool = True

    def validate_call(self, call: ToolCall) -> List[Finding]:
        match = self.find(call)
        if match is None:
            if self.strict:
                return [
                    Finding(
                        code="fixture.missing",
                        message=f"no fixture matched {call.tool}",
                        call_id=call.id,
                        tool=call.tool,
                        index=call.index,
                        details={"input": call.input},
                    )
                ]
            return []
        match.used += 1
        findings: List[Finding] = []
        if match.output is not None and call.output != match.output:
            findings.append(_mismatch("fixture.output", "fixture output did not match transcript", call, match.output, call.output))
        if match.output_contains is not None and not contains_value(call.output, match.output_contains):
            findings.append(
                _mismatch("fixture.output_contains", "fixture output did not contain expected value", call, match.output_contains, call.output)
            )
        if match.error is not None and call.error != match.error:
            findings.append(_mismatch("fixture.error", "fixture error did not match transcript", call, match.error, call.error))
        if match.error is None and call.error not in (None, "", False):
            findings.append(
                Finding(
                    code="fixture.unexpected_error",
                    message="call failed but fixture expected success",
                    call_id=call.id,
                    tool=call.tool,
                    index=call.index,
                    details={"actual_error": call.error},
                )
            )
        return findings

    def find(self, call: ToolCall) -> Optional[MockResponse]:
        for response in self.responses:
            if response.matches(call):
                return response
        return None

    def unused_findings(self) -> List[Finding]:
        findings = []
        if not self.strict:
            return findings
        for response in self.responses:
            if response.used < response.times:
                findings.append(
                    Finding(
                        code="fixture.unused",
                        message=f"fixture for {response.tool} was not used enough times",
                        tool=response.tool,
                        details={"expected_times": response.times, "used": response.used},
                    )
                )
        return findings


def load_fixtures(path: Optional[str]) -> FixtureSet:
    if not path:
        return FixtureSet(strict=False)
    p = Path(path)
    if not p.exists():
        raise FixtureError(f"fixture file not found: {path}")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise FixtureError("fixture file must be a JSON object")
    responses = data.get("responses", data.get("mocks", []))
    if not isinstance(responses, list):
        raise FixtureError("fixture responses must be an array")
    return FixtureSet(
        responses=[_response(item, i) for i, item in enumerate(responses)],
        strict=bool(data.get("strict", True)),
    )


def _response(item: Any, index: int) -> MockResponse:
    if not isinstance(item, dict):
        raise FixtureError(f"fixture response {index} must be an object")
    tool = item.get("tool")
    if not tool:
        raise FixtureError(f"fixture response {index} is missing tool")
    input_exact = item.get("input") if "input" in item else None
    input_contains = item.get("input_contains") if "input_contains" in item else None
    if input_exact is not None and not isinstance(input_exact, dict):
        raise FixtureError(f"fixture response {index} input must be an object")
    if input_contains is not None and not isinstance(input_contains, dict):
        raise FixtureError(f"fixture response {index} input_contains must be an object")
    return MockResponse(
        tool=str(tool),
        input=input_exact,
        input_contains=input_contains,
        output=item.get("output") if "output" in item else None,
        output_contains=item.get("output_contains") if "output_contains" in item else None,
        error=item.get("error") if "error" in item else None,
        times=int(item.get("times", item.get("repeat", 1))),
    )


def _mismatch(code: str, message: str, call: ToolCall, expected: Any, actual: Any) -> Finding:
    return Finding(
        code=code,
        message=message,
        call_id=call.id,
        tool=call.tool,
        index=call.index,
        details={"expected": expected, "actual": actual},
    )
