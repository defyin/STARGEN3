import logging
import logging.config
import os
from pathlib import Path
from typing import Optional, Union

try:
    from DocsGPT.application.core.logging_buffer import InMemoryLogHandler  # type: ignore

    _BUFFER_HANDLER_CLASS = "DocsGPT.application.core.logging_buffer.InMemoryLogHandler"
except Exception:  # pragma: no cover - optional dependency
    InMemoryLogHandler = None  # type: ignore
    _BUFFER_HANDLER_CLASS = ""

LOG_DIR = Path(__file__).resolve().parent / "logs"
DEFAULT_LOG_FILE = LOG_DIR / "app.log"
DEFAULT_ERROR_FILE = LOG_DIR / "error.log"

_configured = False


def _build_logging_config(
    log_file: Path,
    error_file: Path,
    console_level: str,
    file_level: str,
) -> dict:
    root_level = logging.getLevelName(
        min(_coerce_level(console_level), _coerce_level(file_level))
    )
    formatter = {
        "format": "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        "datefmt": "%Y-%m-%d %H:%M:%S",
    }
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": formatter,
            "detailed": formatter,
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "level": console_level,
                "formatter": "standard",
            },
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "level": file_level,
                "formatter": "detailed",
                "filename": str(log_file),
                "maxBytes": 5 * 1024 * 1024,
                "backupCount": 3,
            },
            "error_file": {
                "class": "logging.handlers.RotatingFileHandler",
                "level": "ERROR",
                "formatter": "detailed",
                "filename": str(error_file),
                "maxBytes": 2 * 1024 * 1024,
                "backupCount": 2,
            },
        },
        "root": {
            "handlers": ["console", "file", "error_file"],
            "level": root_level,
        },
    }


def _coerce_level(level: Union[str, int]) -> int:
    if isinstance(level, int):
        return level
    if isinstance(level, str):
        value = getattr(logging, level.upper(), None)
        if isinstance(value, int):
            return value
    raise ValueError(f"Unsupported log level: {level!r}")


def _inject_buffer_handler(config: dict) -> None:
    if not InMemoryLogHandler:
        return
    config["handlers"]["buffer"] = {
        "class": _BUFFER_HANDLER_CLASS,
        "level": "INFO",
        "formatter": "standard",
    }
    config["root"]["handlers"].append("buffer")


def configure_logging(
    *,
    console_level: Optional[str] = None,
    file_level: Optional[str] = None,
) -> None:
    """Configure global logging once."""
    global _configured
    if _configured:
        return

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    console_level = console_level or os.getenv("LOG_CONSOLE_LEVEL", "INFO")
    file_level = file_level or os.getenv("LOG_FILE_LEVEL", "INFO")

    config = _build_logging_config(DEFAULT_LOG_FILE, DEFAULT_ERROR_FILE, console_level, file_level)
    _inject_buffer_handler(config)
    logging.config.dictConfig(config)
    _configured = True


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a configured logger."""
    configure_logging()
    return logging.getLogger(name)
