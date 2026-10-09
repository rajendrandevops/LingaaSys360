from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

SENSITIVE_MARKERS = ("LingaaSys360-Agent ", "enrollment_token", "agent_credential")


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        for marker in SENSITIVE_MARKERS:
            if marker in message:
                message = message.replace(marker, "[REDACTED]")
        return message


def configure_service_logger(log_dir: Path, *, agent_version: str) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("lingaasys_agent.service")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    handler = RotatingFileHandler(
        log_dir / "agent.log",
        maxBytes=1_048_576,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        RedactingFormatter(
            f"%(asctime)s %(levelname)s LingaaSys360-Agent/{agent_version} %(message)s"
        )
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger
