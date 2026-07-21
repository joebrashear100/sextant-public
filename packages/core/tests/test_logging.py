"""Verify structured logging configuration."""

from __future__ import annotations

import logging

from finforge_core.logging import configure_logging, get_logger


def test_get_logger_binds_component() -> None:
    configure_logging(level=logging.INFO, json=True)
    logger = get_logger("test_component")
    # First call materializes the lazy proxy into a real bound logger.
    bound = logger.bind(extra="x")
    assert bound._context.get("component") == "test_component"
    assert bound._context.get("extra") == "x"


def test_configure_logging_idempotent() -> None:
    configure_logging(level=logging.INFO, json=False)
    configure_logging(level=logging.WARNING, json=False)
    logger = get_logger("x")
    logger.info("ignored")
