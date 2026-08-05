import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_LogRecord = logging.LogRecord
std_attrs = set(vars(_LogRecord("", 0, "", 0, "", None, None)))


class JsonFormatter(logging.Formatter):
    """Structured JSON formatter. Extra kwargs passed via ``extra={...}``
    are merged into the top-level JSON object."""

    def format(self, record: _LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in std_attrs and key not in ("message", "asctime"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Return a logger that emits structured JSON to stdout."""
    logger = logging.getLogger(name)
    if not getattr(logger, "_json_configured", False):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger._json_configured = True
    logger.setLevel(level)
    logger.propagate = False
    return logger