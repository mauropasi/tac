"""Logging and diagnostics configuration for Tableau as Code (tac)."""

import logging
import os
import sys
from typing import Optional

LOGGER_NAME = "tac"
_logger: Optional[logging.Logger] = None


def get_logger() -> logging.Logger:
    """Return the global tac logger instance."""
    global _logger
    if _logger is None:
        _logger = logging.getLogger(LOGGER_NAME)
        # Default level from environment variable or INFO
        env_level = os.environ.get("TAC_LOG_LEVEL", "").upper()
        if os.environ.get("TAC_DEBUG") in ("1", "true", "TRUE"):
            level = logging.DEBUG
        elif env_level in ("DEBUG", "INFO", "WARNING", "ERROR"):
            level = getattr(logging, env_level)
        else:
            level = logging.INFO

        _logger.setLevel(level)

        if not _logger.handlers:
            _logger.addHandler(logging.NullHandler())

    return _logger


def configure_logging(verbose: bool = False, debug: bool = False, log_file: Optional[str] = None) -> None:
    """Configure logging verbosity and optional file output for CLI execution."""
    logger = get_logger()

    if debug:
        level = logging.DEBUG
    elif verbose:
        level = logging.INFO
    else:
        level = logging.WARNING

    logger.setLevel(level)

    # Attach or update console handler
    console_handler = None
    for handler in logger.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.FileHandler):
            console_handler = handler
            break

    if console_handler is None:
        console_handler = logging.StreamHandler(sys.stderr)
        logger.addHandler(console_handler)

    console_handler.setLevel(level)
    if debug:
        console_handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s.%(msecs)03d [%(levelname)s] [%(filename)s:%(lineno)d] %(message)s",
                datefmt="%H:%M:%S",
            )
        )
    else:
        console_handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                datefmt="%H:%M:%S",
            )
        )

    if log_file:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s [%(levelname)s] [%(filename)s:%(lineno)d] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(file_handler)
        logger.info(f"Logging diagnostics to file: {log_file}")


logger = get_logger()
