import importlib
import logging
import sys
from contextlib import suppress
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

TEST_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TEST_ROOT.parent

for path in (REPO_ROOT, TEST_ROOT):
    resolved = str(path)
    if resolved not in sys.path:
        sys.path.insert(0, resolved)

from DocsGPT.application.core import logging_buffer


def _flush_root_handlers() -> None:
    """Force any buffered handlers to write to disk/streams for inspection."""
    root = logging.getLogger()
    for handler in root.handlers:
        flush = getattr(handler, "flush", None)
        if callable(flush):
            flush()


@pytest.fixture
def logging_env(tmp_path, monkeypatch):
    """Provide a clean logging_config module wired to temporary log files."""
    module = importlib.import_module("logging_config")
    module = importlib.reload(module)

    log_dir = tmp_path / "logs"
    monkeypatch.setattr(module, "LOG_DIR", log_dir)
    monkeypatch.setattr(module, "DEFAULT_LOG_FILE", log_dir / "app.log")
    monkeypatch.setattr(module, "DEFAULT_ERROR_FILE", log_dir / "error.log")
    module._configured = False

    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    for handler in original_handlers:
        root.removeHandler(handler)

    logging_buffer.LOG_BUFFER.clear()

    yield module, log_dir

    for handler in list(root.handlers):
        root.removeHandler(handler)
        with suppress(Exception):
            handler.flush()  # type: ignore[attr-defined]
            if isinstance(handler, RotatingFileHandler):
                handler.close()

    for handler in original_handlers:
        root.addHandler(handler)
    root.setLevel(original_level)
    logging_buffer.LOG_BUFFER.clear()
    module._configured = False


def test_logging_handlers_and_directories_are_ready(logging_env):
    module, log_dir = logging_env
    module.configure_logging(console_level="INFO", file_level="WARNING")

    logger = module.get_logger("log-test")
    logger.info("boot message")
    _flush_root_handlers()

    assert log_dir.exists()
    assert module.DEFAULT_LOG_FILE.exists()
    assert module.DEFAULT_ERROR_FILE.exists()

    root = logging.getLogger()
    has_console = any(isinstance(h, logging.StreamHandler) for h in root.handlers)
    file_handlers = [h for h in root.handlers if isinstance(h, RotatingFileHandler)]
    has_buffer = any(isinstance(h, logging_buffer.InMemoryLogHandler) for h in root.handlers)

    assert has_console
    assert len(file_handlers) == 2
    file_targets = {handler.baseFilename for handler in file_handlers}
    assert file_targets == {str(module.DEFAULT_LOG_FILE), str(module.DEFAULT_ERROR_FILE)}
    assert has_buffer


def test_info_and_error_logs_are_written(logging_env):
    module, _ = logging_env
    module.configure_logging(console_level="INFO", file_level="INFO")

    logger = module.get_logger("writer-test")
    info_message = "info message for app log"
    error_message = "error message for error log"

    logger.info(info_message)
    logger.error(error_message)
    _flush_root_handlers()

    app_log_text = module.DEFAULT_LOG_FILE.read_text(encoding="utf-8")
    error_log_text = module.DEFAULT_ERROR_FILE.read_text(encoding="utf-8")

    assert info_message in app_log_text
    assert error_message in app_log_text
    assert info_message not in error_log_text
    assert error_message in error_log_text

    latest_logs = logging_buffer.get_logs(limit=5)
    assert any(info_message in entry["message"] for entry in latest_logs)
    assert any(error_message in entry["message"] for entry in latest_logs)


def test_console_level_can_be_more_verbose_than_file_level(logging_env, capsys):
    module, _ = logging_env
    module.configure_logging(console_level="DEBUG", file_level="ERROR")

    logger = module.get_logger("console-test")
    debug_message = "console debug visibility check"
    logger.debug(debug_message)
    _flush_root_handlers()

    captured = capsys.readouterr()
    combined_output = f"{captured.out}\n{captured.err}"
    assert debug_message in combined_output
