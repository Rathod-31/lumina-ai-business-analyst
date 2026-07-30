"""Central logging configuration.

Usage:
    from config.logging_config import setup_logging, get_logger
    setup_logging()                 # call once at app startup
    log = get_logger(__name__)
    log.info("hello")

Provides console output plus a rotating file handler under ./logs/app.log.
Honors LOG_LEVEL / DEBUG from settings.
"""
from __future__ import annotations

import logging
import logging.config
from pathlib import Path

from config.settings import settings

LOG_DIR = settings.root_dir / "logs"
LOG_FILE = LOG_DIR / "app.log"

_CONFIGURED = False

CONSOLE_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
FILE_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(level: str | None = None) -> None:
    """Configure root logging once. Idempotent."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    resolved_level = (level or settings.LOG_LEVEL).upper()

    config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "console": {"format": CONSOLE_FORMAT, "datefmt": DATE_FORMAT},
            "file": {"format": FILE_FORMAT, "datefmt": DATE_FORMAT},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "console",
                "level": resolved_level,
                "stream": "ext://sys.stdout",
            },
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "formatter": "file",
                "level": resolved_level,
                "filename": str(LOG_FILE),
                "maxBytes": 5_000_000,
                "backupCount": 3,
                "encoding": "utf-8",
            },
        },
        "root": {"level": resolved_level, "handlers": ["console", "file"]},
    }

    logging.config.dictConfig(config)
    _CONFIGURED = True
    logging.getLogger(__name__).debug(
        "Logging configured (level=%s, file=%s)", resolved_level, LOG_FILE
    )


def get_logger(name: str = "ai-business-analyst") -> logging.Logger:
    """Return a logger, auto-initializing config on first use."""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)
