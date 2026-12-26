"""Structured logging. Replaces the print() calls scattered through the services."""
import logging
import sys

import structlog

from core.config import get_settings


def configure_logging(service: str) -> structlog.BoundLogger:
    settings = get_settings()
    logging.basicConfig(format="%(message)s", stream=sys.stdout,
                        level=getattr(logging, settings.log_level))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty()),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, settings.log_level)
        ),
        cache_logger_on_first_use=True,
    )
    return structlog.get_logger().bind(service=service)
