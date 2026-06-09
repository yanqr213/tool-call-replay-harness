"""Offline replay and assertions for AI agent tool-call transcripts."""

from .engine import ReplayHarness, ReplayResult, run_from_config
from .models import Finding, ToolCall
from .redaction import redact_transcript_file, redact_value
from .scaffold import scaffold_from_transcript

__all__ = [
    "Finding",
    "ReplayHarness",
    "ReplayResult",
    "ToolCall",
    "redact_transcript_file",
    "redact_value",
    "run_from_config",
    "scaffold_from_transcript",
]

__version__ = "0.3.0"
