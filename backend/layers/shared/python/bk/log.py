"""Structured logging helper (blueprint 19.2). Callers pass ids and enums only (17.3)."""
import os

from aws_lambda_powertools import Logger


def get_logger(service: str | None = None) -> Logger:
    return Logger(service=service or os.environ.get("POWERTOOLS_SERVICE_NAME", "bk"))


def emit(logger: Logger, event: str, **fields) -> None:
    logger.info(event, extra={"event": event, "env": os.environ.get("ENV"), **fields})
