"""Safe logging and redaction helpers."""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterable
from typing import Any


REDACTION_MARKER = "[REDACTED]"


def redact_secret(value: Any) -> str:
    """Return a redaction marker for any non-empty secret-like value."""
    if value is None:
        return ""
    if str(value) == "":
        return ""
    return REDACTION_MARKER


def redact_text(text: Any, secrets: Iterable[Any] | None = None) -> str:
    """Redact known secret values from text."""
    if text is None:
        return ""

    redacted = str(text)
    for secret in secrets or ():
        if secret is None:
            continue
        secret_text = str(secret)
        if not secret_text:
            continue
        redacted = redacted.replace(secret_text, REDACTION_MARKER)
    return redacted


class SafeLogFilter(logging.Filter):
    """Logging filter that redacts configured secrets from records."""

    def __init__(self, secrets: Iterable[Any] | None = None) -> None:
        super().__init__()
        self.secrets = tuple(str(secret) for secret in secrets or () if secret)

    def filter(self, record: logging.LogRecord) -> bool:
        rendered = record.getMessage()
        record.msg = redact_text(rendered, self.secrets)
        record.args = ()

        if record.exc_text:
            record.exc_text = redact_text(record.exc_text, self.secrets)
        return True


def configure_logging(
    *,
    secrets: Iterable[Any] | None = None,
    level: int = logging.INFO,
    logger_name: str | None = None,
) -> logging.Logger:
    """Configure a logger with safe formatting and redaction."""
    logger = logging.getLogger(logger_name)
    logger.setLevel(level)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        logger.addHandler(handler)

    for handler in logger.handlers:
        handler.addFilter(SafeLogFilter(secrets))

    logger.addFilter(SafeLogFilter(secrets))
    return logger
