from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

SENSITIVE_MARKERS = ("lingaasys360-agent ", "enrollment_token", "agent_credential",
                     "access_token", "pending_token", "password", "totp_secret")


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if any(marker in message.lower() for marker in SENSITIVE_MARKERS):
            message = "[REDACTED sensitive diagnostic]"
        return message


class StructuredFormatter(RedactingFormatter):
    def __init__(self, agent_version: str):
        super().__init__()
        self.agent_version = agent_version

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "agent_version": self.agent_version,
            "message": super().format(record),
        }, ensure_ascii=True)


def configure_service_logger(log_dir: Path, *, agent_version: str) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("lingaasys_agent.service")
    logger.setLevel(logging.INFO)
    for existing in logger.handlers[:]:
        logger.removeHandler(existing)
        existing.close()
    handler = RotatingFileHandler(
        log_dir / "agent.log",
        maxBytes=1_048_576,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        StructuredFormatter(agent_version)
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger
