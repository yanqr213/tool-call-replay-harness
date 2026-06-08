"""Offline replay and assertions for AI agent tool-call transcripts."""

from .engine import ReplayHarness, ReplayResult, run_from_config
from .models import Finding, ToolCall
from .scaffold import scaffold_from_transcript

__all__ = [
    "Finding",
    "ReplayHarness",
    "ReplayResult",
    "ToolCall",
    "run_from_config",
    "scaffold_from_transcript",
]

__version__ = "0.2.0"
