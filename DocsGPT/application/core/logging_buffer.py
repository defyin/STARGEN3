"""In-memory log buffer for realtime operations UI."""
from __future__ import annotations

import logging
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Dict, List

LOG_BUFFER: Deque[Dict[str, str]] = deque(maxlen=500)


class InMemoryLogHandler(logging.Handler):
    """Logging handler that stores formatted records in memory."""

    def emit(self, record: logging.LogRecord) -> None:  # noqa: D401
        try:
            message = self.format(record)
        except Exception:  # pragma: no cover - fallback formatting
            message = record.getMessage()

        LOG_BUFFER.append(
            {
                "created": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
                "level": record.levelname,
                "message": message,
                "module": record.module,
                "name": record.name,
            }
        )


def get_logs(limit: int = 200) -> List[Dict[str, str]]:
    """Return the newest log entries up to the specified limit."""
    if limit <= 0:
        return []
    snapshot = list(LOG_BUFFER)
    return snapshot[-limit:]
