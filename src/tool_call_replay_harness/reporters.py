"""Report renderers."""

import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Dict, Iterable
from xml.etree.ElementTree import Element, SubElement, tostring

from .models import ReplayResult


def write_reports(result: ReplayResult, outputs: Dict[str, str]) -> None:
    for kind, path in outputs.items():
        if not path:
            continue
        write_report(result, kind, path)


def write_report(result: ReplayResult, kind: str, path: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if kind == "json":
        p.write_text(render_json(result), encoding="utf-8")
    elif kind == "markdown":
        p.write_text(render_markdown(result), encoding="utf-8")
    elif kind == "junit":
        p.write_text(render_junit(result), encoding="utf-8")
    else:
        raise ValueError(f"unsupported report kind: {kind}")


def render_json(result: ReplayResult) -> str:
    data = dict(result.to_dict())
    data["generated_at"] = datetime.now(timezone.utc).isoformat()
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render_markdown(result: ReplayResult) -> str:
    status = "PASS" if result.passed else "FAIL"
    lines = [
        f"# Tool Call Replay Report: {result.name}",
        "",
        f"- Status: **{status}**",
        f"- Exit code: `{result.exit_code}`",
        f"- Total calls: `{result.stats.total_calls}`",
        f"- Failed calls: `{result.stats.failed_calls}`",
        f"- Duration: `{result.stats.duration_ms:.0f} ms`",
        "",
        "## Calls By Tool",
        "",
    ]
    if result.stats.by_tool:
        lines.extend(["| Tool | Calls |", "| --- | ---: |"])
        for tool, count in sorted(result.stats.by_tool.items()):
            lines.append(f"| `{tool}` | {count} |")
    else:
        lines.append("_No calls._")
    lines.extend(["", "## Findings", ""])
    if result.findings:
        lines.extend(["| Severity | Code | Tool | Call | Message |", "| --- | --- | --- | --- | --- |"])
        for finding in result.findings:
            lines.append(
                "| {severity} | `{code}` | {tool} | {call} | {message} |".format(
                    severity=finding.severity,
                    code=finding.code,
                    tool=f"`{finding.tool}`" if finding.tool else "",
                    call=f"`{finding.call_id}`" if finding.call_id else "",
                    message=_md(str(finding.message)),
                )
            )
    else:
        lines.append("No findings.")
    return "\n".join(lines) + "\n"


def render_junit(result: ReplayResult) -> str:
    failures = len(result.findings)
    suite = Element(
        "testsuite",
        {
            "name": result.name,
            "tests": str(max(1, failures)),
            "failures": str(failures),
            "errors": "0",
            "time": f"{result.stats.duration_ms / 1000:.3f}",
        },
    )
    if result.findings:
        for finding in result.findings:
            case = SubElement(
                suite,
                "testcase",
                {
                    "classname": "tool_call_replay_harness",
                    "name": finding.code,
                    "time": "0",
                },
            )
            failure = SubElement(case, "failure", {"message": finding.message, "type": finding.code})
            failure.text = json.dumps(finding.to_dict(), ensure_ascii=False)
    else:
        SubElement(suite, "testcase", {"classname": "tool_call_replay_harness", "name": "replay", "time": "0"})
    xml = tostring(suite, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n"


def console_summary(result: ReplayResult) -> str:
    status = "PASS" if result.passed else "FAIL"
    lines = [
        f"{status} {result.name}: {result.stats.total_calls} calls, {result.stats.failed_calls} failed calls, {len(result.findings)} findings",
    ]
    for finding in result.findings[:10]:
        location = f" [{finding.tool}/{finding.call_id}]" if finding.tool or finding.call_id else ""
        lines.append(f"- {finding.code}{location}: {finding.message}")
    if len(result.findings) > 10:
        lines.append(f"- ... {len(result.findings) - 10} more findings")
    return "\n".join(lines)


def _md(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")
