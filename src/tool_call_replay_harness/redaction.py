"""Redact sensitive values from replay transcripts while preserving shape."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .errors import TranscriptError
from .transcript import _extract_records


DEFAULT_REPLACEMENT = "<redacted>"
DEFAULT_PRIVATE_URL = "https://redacted.local/"

SENSITIVE_KEYWORDS = (
    "api_key",
    "apikey",
    "authorization",
    "auth_token",
    "bearer",
    "cookie",
    "credential",
    "jwt",
    "key",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "session",
    "token",
)

SAFE_KEY_EXCEPTIONS = (
    "access_token_count",
    "key_count",
    "keyboard",
    "password_required",
    "secret_santa",
    "token_count",
)

SAFE_SUFFIXES = ("_count", "_counts", "_enabled", "_present", "_required")

TEXT_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("github_token", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9_]{20,})\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    (
        "authorization_header",
        re.compile(r"(?i)\b(authorization\s*[:=]\s*)(bearer|basic|token)\s+([A-Za-z0-9._~+/=-]{8,})"),
    ),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
)

PRIVATE_HOST_PATTERNS = (
    re.compile(r"(?i)(^|\.)localhost$"),
    re.compile(r"(?i)(^|\.)local$"),
    re.compile(r"(?i)(^|\.)internal$"),
    re.compile(r"(?i)(^|\.)corp$"),
    re.compile(r"(?i)(^|\.)lan$"),
    re.compile(r"^10\."),
    re.compile(r"^127\."),
    re.compile(r"^172\.(1[6-9]|2[0-9]|3[0-1])\."),
    re.compile(r"^192\.168\."),
)

URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+")
SENSITIVE_QUERY_KEYS = {
    "access_token",
    "api_key",
    "apikey",
    "auth",
    "code",
    "client_secret",
    "key",
    "password",
    "secret",
    "sig",
    "signature",
    "token",
}


@dataclass
class RedactionContext:
    counts: Dict[str, int] = field(default_factory=dict)
    placeholders: Dict[Tuple[str, str], str] = field(default_factory=dict)

    def placeholder(self, kind: str, value: Any, template: str = DEFAULT_REPLACEMENT) -> str:
        raw = str(value)
        key = (kind, raw)
        self.counts[kind] = self.counts.get(kind, 0) + 1
        if key in self.placeholders:
            return self.placeholders[key]
        index = 1 + sum(1 for existing_kind, _ in self.placeholders if existing_kind == kind)
        if template == DEFAULT_REPLACEMENT:
            replacement = f"<redacted:{kind}:{index}>"
        else:
            replacement = template.format(kind=kind, index=index)
        self.placeholders[key] = replacement
        return replacement


def redact_transcript_file(
    input_path: str,
    output_path: Optional[str] = None,
    *,
    replacement: str = DEFAULT_REPLACEMENT,
    private_url: str = DEFAULT_PRIVATE_URL,
    sort_keys: bool = True,
) -> Dict[str, Any]:
    """Redact a transcript file and optionally write the sanitized copy."""

    source = Path(input_path)
    if not source.exists():
        raise TranscriptError(f"transcript not found: {input_path}")
    text = source.read_text(encoding="utf-8")
    if not text.strip():
        raise TranscriptError("transcript is empty")
    payload, output_text, summary = _redact_text_payload(
        text,
        is_jsonl=source.suffix.lower() == ".jsonl",
        replacement=replacement,
        private_url=private_url,
        sort_keys=sort_keys,
    )
    if output_path:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(output_text, encoding="utf-8")
    return {
        "input": str(source),
        "output": str(Path(output_path)) if output_path else None,
        "summary": summary,
        "preview": payload,
    }


def redact_value(
    value: Any,
    *,
    replacement: str = DEFAULT_REPLACEMENT,
    private_url: str = DEFAULT_PRIVATE_URL,
) -> Tuple[Any, Dict[str, Any]]:
    context = RedactionContext()
    redacted = _redact_value(value, (), context, replacement, private_url)
    return redacted, _summary_from_context(context)


def redact_calls(calls: Iterable[Any], *, replacement: str = DEFAULT_REPLACEMENT) -> Tuple[List[Any], Dict[str, Any]]:
    values = [call.to_dict() if hasattr(call, "to_dict") else deepcopy(call) for call in calls]
    return redact_value(values, replacement=replacement)


def _redact_text_payload(
    text: str,
    *,
    is_jsonl: bool,
    replacement: str,
    private_url: str,
    sort_keys: bool,
) -> Tuple[Any, str, Dict[str, Any]]:
    context = RedactionContext()
    if is_jsonl:
        rows = []
        for line_no, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise TranscriptError(f"invalid JSONL on line {line_no}: {exc}") from exc
            redacted = _redact_value(row, (), context, replacement, private_url)
            rows.append(redacted)
        output = "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=sort_keys) for row in rows) + "\n"
        return rows, output, _summary_from_context(context)

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TranscriptError(f"invalid JSON transcript: {exc}") from exc
    redacted_payload = _redact_value(payload, (), context, replacement, private_url)
    _extract_records(redacted_payload)
    output = json.dumps(redacted_payload, ensure_ascii=False, indent=2, sort_keys=sort_keys) + "\n"
    return redacted_payload, output, _summary_from_context(context)


def _redact_value(
    value: Any,
    path: Tuple[str, ...],
    context: RedactionContext,
    replacement: str,
    private_url: str,
) -> Any:
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            key_kind = _sensitive_key_kind(key_text)
            if key_kind:
                if item not in (None, "", False):
                    result[key_text] = context.placeholder(key_kind, item, replacement)
                else:
                    result[key_text] = item
            else:
                result[key_text] = _redact_value(item, path + (key_text,), context, replacement, private_url)
        return result
    if isinstance(value, list):
        return [_redact_value(item, path + (str(index),), context, replacement, private_url) for index, item in enumerate(value)]
    if isinstance(value, str):
        return _redact_string(value, context, replacement, private_url)
    return value


def _redact_string(value: str, context: RedactionContext, replacement: str, private_url: str) -> str:
    result = value

    def auth_repl(match: re.Match[str]) -> str:
        return f"{match.group(1)}{match.group(2)} {context.placeholder('authorization_header', match.group(3), replacement)}"

    for name, pattern in TEXT_PATTERNS:
        if name == "authorization_header":
            result = pattern.sub(auth_repl, result)
            continue
        result = pattern.sub(lambda match, kind=name: context.placeholder(kind, match.group(0), replacement), result)

    def url_repl(match: re.Match[str]) -> str:
        url = match.group(0)
        if _private_url(url):
            return context.placeholder("private_url", url, private_url.rstrip("/") + "/{kind}-{index}")
        return _redact_public_url_query(url, context, replacement)

    result = URL_PATTERN.sub(url_repl, result)
    return result


def _sensitive_key_kind(key: str) -> Optional[str]:
    normalized = re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
    if not normalized or normalized in SAFE_KEY_EXCEPTIONS:
        return None
    if normalized.endswith(SAFE_SUFFIXES):
        return None
    if normalized in SENSITIVE_KEYWORDS:
        return normalized
    parts = normalized.split("_")
    if "authorization" in parts:
        return "authorization"
    if "cookie" in parts:
        return "cookie"
    for token in ("password", "secret", "token", "jwt"):
        if token in parts:
            return token
    if normalized.endswith("_key") or normalized in {"key", "api_key", "apikey", "private_key"}:
        return normalized
    return None


def _private_url(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not host:
        return False
    if parts.username or parts.password:
        return True
    return any(pattern.search(host) for pattern in PRIVATE_HOST_PATTERNS)


def _redact_public_url_query(url: str, context: RedactionContext, replacement: str) -> str:
    parts = urlsplit(url)
    if not parts.query:
        return url
    changed = False
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key.lower() in SENSITIVE_QUERY_KEYS:
            query.append((key, context.placeholder("url_query", value, replacement)))
            changed = True
        else:
            query.append((key, value))
    if not changed:
        return url
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _summary_from_context(context: RedactionContext) -> Dict[str, Any]:
    total = sum(context.counts.values())
    return {
        "redaction_count": total,
        "unique_value_count": len(context.placeholders),
        "by_type": dict(sorted(context.counts.items())),
    }
