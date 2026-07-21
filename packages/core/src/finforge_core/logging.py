"""Structured logging setup. Every package imports `get_logger` from here."""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog
from structlog.types import Processor


def configure_logging(*, level: int = logging.INFO, json: bool = True) -> None:
    """Configure structlog once per process.

    Idempotent: safe to call multiple times. Tests call this with json=False
    for readable output; production uses json=True.
    """
    logging.basicConfig(
        level=level,
        format="%(message)s",
        stream=sys.stdout,
        force=True,
    )
    processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    processors.append(
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str, **initial: Any) -> Any:
    """Return a logger with `component=name` already bound.

    Returns ``Any`` because structlog returns a lazy proxy until first use,
    not a fully-typed BoundLogger. Callers treat it as duck-typed.
    """
    return structlog.get_logger(component=name, **initial)
