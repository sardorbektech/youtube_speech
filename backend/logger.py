"""
YouTube Uzbek Speaker - Unified Structured Logger Module.
Global GEMINI.md Qoida 12 (Logging va Xatoliklarni Boshqarish) asosida yaratilgan.
"""

import logging
import os
import sys

LOG_LEVEL_STR = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_STR, logging.INFO)

# Root logger for the package
_ROOT_LOGGER_NAME = "youtube_speaker"
_logger = logging.getLogger(_ROOT_LOGGER_NAME)

if not _logger.handlers:
    _logger.setLevel(LOG_LEVEL)

    # Console Handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(LOG_LEVEL)

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
        datefmt="%H:%M:%S"
    )
    ch.setFormatter(formatter)
    _logger.addHandler(ch)
    _logger.propagate = False


def get_logger(submodule: str = "") -> logging.Logger:
    """
    Submodul uchun moslashtirilgan structured logger qaytaradi.
    Masalan: get_logger("translator") -> youtube_speaker.translator
    """
    if submodule:
        name = f"{_ROOT_LOGGER_NAME}.{submodule}"
    else:
        name = _ROOT_LOGGER_NAME
    return logging.getLogger(name)
