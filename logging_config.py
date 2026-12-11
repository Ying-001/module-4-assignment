"""Centralized logging configuration safe for both local and Vercel serverless."""

import logging
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_PATH = Path("/tmp/app.log") if os.getenv("VERCEL") else (BASE_DIR / "app.log")


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("order_ai_app")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s")

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    try:
        file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError as exc:
        logger.warning("Could not attach file log handler at %s: %s", LOG_PATH, exc)

    return logger


def read_recent_logs(max_lines: int = 40) -> str:
    if not LOG_PATH.exists():
        return "Chưa có file log."
    try:
        lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:]) if lines else "Log trống."
    except OSError as exc:
        return f"Không thể đọc log: {exc}"


logger = configure_logging()
