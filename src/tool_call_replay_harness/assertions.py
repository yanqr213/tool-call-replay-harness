"""Assertion engine for replayed tool calls."""

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Sequence

from .jsonutil import MISSING, contains_value, get_path
from .models import Finding, ToolCall


def evaluate_assertions(calls: Sequence[ToolCall], assertions: Dict[str, Any]) -> List[Finding]:
    """Evaluate configured assertions against normalized calls."""

    findings: List[Finding] = []
    findings.extend(check_order(calls, assertions.get("order")))
    findings.extend(check_required_tools(calls, assertions.get("required_tools", [])))
    findings.extend(check_forbidden_tools(calls, assertions.get("forbidden_tools", [])))
    findings.extend(check_counts(calls, assertions.get("counts", {})))
    findings.extend(check_retries(calls, assertions.get("retries", {})))
    findings.extend(check_errors(calls, assertions.get("errors", {})))
    findings.extend(check_budget(calls, assertions.get("budget", {})))
    findings.extend(check_contracts(calls, assertions.get("contracts", [])))
    return findings


def check_order(calls: Sequence[ToolCall], expected: Any) -> List[Finding]:
    if not expected:
        return []
    actual = [call.tool for call in calls]
    if isinstance(expected, dict):
        sequence = expected.get("sequence", [])
        mode = expected.get("mode", "contains")
    else:
        sequence = expected
        mode = "contains"
    if not isinstance(sequence, list):
        return [Finding(code="config.order", message="order sequence must be an array")]
    if mode == "exact":
        if actual != sequence:
            return [Finding(code="order.exact", message="tool call order did not exactly match", details={"expected": sequence, "actual": actual})]
        return []
    if mode == "prefix":
        if actual[: len(sequence)] != sequence:
            return [Finding(code="order.prefix", message="tool call order did not match prefix", details={"expected": sequence, "actual": actual})]
        return []
    missing_index = _subsequence_missing(actual, sequence)
    if missing_index is not None:
        return [
            Finding(
                code="order.contains",
                message="tool call order did not contain expected sequence",
                details={"expected": sequence, "actual": actual, "missing_expected_index": missing_index},
            )
        ]
    return []


def _subsequence_missing(actual: List[str], expected: List[str]) -> Any:
    pos = 0
    for item in actual:
        if pos < len(expected) and item == expected[pos]:
            pos += 1
    return None if pos == len(expected) else pos


def check_required_tools(calls: Sequence[ToolCall], required: Iterable[str]) -> List[Finding]:
    actual = {call.tool for call in calls}
    return [
        Finding(code="tool.required", message=f"required tool was not called: {tool}", tool=tool)
        for tool in required
        if tool not in actual
    ]


def check_forbidden_tools(calls: Sequence[ToolCall], forbidden: Iterable[str]) -> List[Finding]:
    forbidden_set = set(forbidden)
    return [
        Finding(
            code="tool.forbidden",
            message=f"forbidden tool was called: {call.tool}",
            call_id=call.id,
            tool=call.tool,
            index=call.index,
        )
        for call in calls
        if call.tool in forbidden_set
    ]


def check_counts(calls: Sequence[ToolCall], counts: Dict[str, Any]) -> List[Finding]:
    actual_counts = defaultdict(int)
    for call in calls:
        actual_counts[call.tool] += 1
    findings = []
    for tool, rule in counts.items():
        actual = actual_counts[tool]
        if isinstance(rule, int):
            rule = {"eq": rule}
        for op, expected in rule.items():
            if not _compare_number(actual, op, expected):
                findings.append(
                    Finding(
                        code="count." + op,
                        message=f"tool {tool} count violated {op} {expected}",
                        tool=tool,
                        details={"expected": expected, "actual": actual},
                    )
                )
    return findings


def check_retries(calls: Sequence[ToolCall], rule: Dict[str, Any]) -> List[Finding]:
    if not rule:
        return []
    max_attempts = rule.get("max_attempts")
    require_after_error = bool(rule.get("require_retry_after_error", False))
    findings = []
    grouped = defaultdict(list)
    for call in calls:
        grouped[_retry_key(call)].append(call)
        if max_attempts is not None and call.attempt > max_attempts:
            findings.append(
                Finding(
                    code="retry.max_attempts",
                    message=f"call attempt exceeded max_attempts {max_attempts}",
                    call_id=call.id,
                    tool=call.tool,
                    index=call.index,
                    details={"attempt": call.attempt, "max_attempts": max_attempts},
                )
            )
    if require_after_error:
        for position, call in enumerate(calls):
            if not call.failed:
                continue
            later_same_tool = [candidate for candidate in calls[position + 1 :] if candidate.tool == call.tool]
            if not later_same_tool:
                findings.append(
                    Finding(
                        code="retry.after_error",
                        message="final failed call had no retry",
                        call_id=call.id,
                        tool=call.tool,
                        index=call.index,
                    )
                )
            elif later_same_tool[0].failed:
                findings.append(
                    Finding(
                        code="retry.after_error",
                        message="failed call retry did not recover",
                        call_id=call.id,
                        tool=call.tool,
                        index=call.index,
                    )
                )
    return findings


def _retry_key(call: ToolCall) -> str:
    base = call.metadata.get("retry_group") or call.metadata.get("operation_id") or call.id
    return f"{call.tool}:{base}"


def check_errors(calls: Sequence[ToolCall], rule: Dict[str, Any]) -> List[Finding]:
    if not rule:
        return []
    findings = []
    allow = bool(rule.get("allow", True))
    max_errors = rule.get("max")
    failed = [call for call in calls if call.failed]
    if not allow and failed:
        findings.extend(
            Finding(
                code="error.disallowed",
                message="tool call had an error but errors are disallowed",
                call_id=call.id,
                tool=call.tool,
                index=call.index,
                details={"error": call.error},
            )
            for call in failed
        )
    if max_errors is not None and len(failed) > max_errors:
        findings.append(
            Finding(
                code="error.max",
                message=f"too many tool call errors: {len(failed)} > {max_errors}",
                details={"actual": len(failed), "max": max_errors},
            )
        )
    recovery = rule.get("recovery")
    if recovery:
        findings.extend(check_error_recovery(calls, recovery))
    return findings


def check_error_recovery(calls: Sequence[ToolCall], recovery: Dict[str, Any]) -> List[Finding]:
    within = int(recovery.get("within_calls", 1))
    tool = recovery.get("tool")
    require_success = bool(recovery.get("require_success", True))
    findings = []
    for position, call in enumerate(calls):
        if not call.failed:
            continue
        window = calls[position + 1 : position + 1 + within]
        candidates = [candidate for candidate in window if tool is None or candidate.tool == tool]
        if require_success:
            candidates = [candidate for candidate in candidates if not candidate.failed]
        if not candidates:
            findings.append(
                Finding(
                    code="error.recovery",
                    message="failed call did not recover within configured window",
                    call_id=call.id,
                    tool=call.tool,
                    index=call.index,
                    details={"within_calls": within, "recovery_tool": tool},
                )
            )
    return findings


def check_budget(calls: Sequence[ToolCall], budget: Dict[str, Any]) -> List[Finding]:
    if not budget:
        return []
    total_calls = len(calls)
    total_duration = sum(call.duration_ms or 0 for call in calls)
    findings = []
    if "max_calls" in budget and total_calls > budget["max_calls"]:
        findings.append(
            Finding(code="budget.max_calls", message="tool call budget exceeded", details={"actual": total_calls, "max": budget["max_calls"]})
        )
    if "max_duration_ms" in budget and total_duration > budget["max_duration_ms"]:
        findings.append(
            Finding(
                code="budget.max_duration_ms",
                message="duration budget exceeded",
                details={"actual": total_duration, "max": budget["max_duration_ms"]},
            )
        )
    per_tool = budget.get("per_tool", {})
    for tool, rule in per_tool.items():
        tool_calls = [call for call in calls if call.tool == tool]
        count = len(tool_calls)
        duration = sum(call.duration_ms or 0 for call in tool_calls)
        if "max_calls" in rule and count > rule["max_calls"]:
            findings.append(
                Finding(
                    code="budget.per_tool.max_calls",
                    message=f"{tool} exceeded per-tool call budget",
                    tool=tool,
                    details={"actual": count, "max": rule["max_calls"]},
                )
            )
        if "max_duration_ms" in rule and duration > rule["max_duration_ms"]:
            findings.append(
                Finding(
                    code="budget.per_tool.max_duration_ms",
                    message=f"{tool} exceeded per-tool duration budget",
                    tool=tool,
                    details={"actual": duration, "max": rule["max_duration_ms"]},
                )
            )
    return findings


def check_contracts(calls: Sequence[ToolCall], contracts: List[Dict[str, Any]]) -> List[Finding]:
    findings = []
    for contract in contracts:
        tool = contract.get("tool")
        matching = [call for call in calls if tool is None or call.tool == tool]
        if contract.get("required", False) and not matching:
            findings.append(Finding(code="contract.required", message=f"contract tool was not called: {tool}", tool=tool))
        for call in matching:
            findings.extend(_check_call_contract(call, contract))
    return findings


def _check_call_contract(call: ToolCall, contract: Dict[str, Any]) -> List[Finding]:
    findings = []
    for path in contract.get("input_required", []):
        if get_path(call.input, path) is MISSING:
            findings.append(_field_finding("contract.input_required", "required input field is missing", call, path))
    for path, expected in contract.get("input_equals", {}).items():
        actual = get_path(call.input, path)
        if actual != expected:
            findings.append(_field_finding("contract.input_equals", "input field did not equal expected value", call, path, expected, actual))
    for path, expected_type in contract.get("input_types", {}).items():
        actual = get_path(call.input, path)
        if actual is MISSING or not _type_matches(actual, expected_type):
            findings.append(_field_finding("contract.input_type", "input field type did not match", call, path, expected_type, actual))
    for path in contract.get("output_required", []):
        if get_path(call.output, path) is MISSING:
            findings.append(_field_finding("contract.output_required", "required output field is missing", call, path))
    for path, expected in contract.get("output_equals", {}).items():
        actual = get_path(call.output, path)
        if actual != expected:
            findings.append(_field_finding("contract.output_equals", "output field did not equal expected value", call, path, expected, actual))
    for path, expected_type in contract.get("output_types", {}).items():
        actual = get_path(call.output, path)
        if actual is MISSING or not _type_matches(actual, expected_type):
            findings.append(_field_finding("contract.output_type", "output field type did not match", call, path, expected_type, actual))
    if "input_contains" in contract and not contains_value(call.input, contract["input_contains"]):
        findings.append(_field_finding("contract.input_contains", "input did not contain expected subset", call, "", contract["input_contains"], call.input))
    if "output_contains" in contract and not contains_value(call.output, contract["output_contains"]):
        findings.append(_field_finding("contract.output_contains", "output did not contain expected subset", call, "", contract["output_contains"], call.output))
    return findings


def _field_finding(code: str, message: str, call: ToolCall, path: str, expected: Any = None, actual: Any = None) -> Finding:
    details = {"path": path}
    if expected is not None:
        details["expected"] = expected
    if actual is not None and actual is not MISSING:
        details["actual"] = actual
    return Finding(code=code, message=message, call_id=call.id, tool=call.tool, index=call.index, details=details)


def _type_matches(value: Any, expected_type: str) -> bool:
    mapping = {
        "object": dict,
        "array": list,
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "null": type(None),
    }
    typ = mapping.get(expected_type)
    if typ is None:
        return False
    if expected_type == "number" and isinstance(value, bool):
        return False
    if expected_type == "integer" and isinstance(value, bool):
        return False
    return isinstance(value, typ)


def _compare_number(actual: float, op: str, expected: float) -> bool:
    if op == "eq":
        return actual == expected
    if op == "min":
        return actual >= expected
    if op == "max":
        return actual <= expected
    if op == "gt":
        return actual > expected
    if op == "gte":
        return actual >= expected
    if op == "lt":
        return actual < expected
    if op == "lte":
        return actual <= expected
    return False
