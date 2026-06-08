"""Project-specific exceptions."""


class HarnessError(Exception):
    """Base class for expected harness errors."""


class ConfigError(HarnessError):
    """Raised when a configuration file is invalid."""


class TranscriptError(HarnessError):
    """Raised when transcript data cannot be parsed."""


class FixtureError(HarnessError):
    """Raised when fixture data cannot be parsed or applied."""
