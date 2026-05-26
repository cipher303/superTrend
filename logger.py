"""
logger.py — Structured JSON trade logging + console output.
"""

import logging
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from config import TRADE_LOG_FILE


# ─── Console Logger ───────────────────────────────────────────────────────────

def get_logger(name: str) -> logging.Logger:
    """Return a module-level logger with consistent formatting."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        fmt = logging.Formatter(
            fmt="%(asctime)s  [%(levelname)-8s]  %(name)s — %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(fmt)
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
    return logger


# ─── Trade Journal (JSONL) ────────────────────────────────────────────────────

def log_trade_event(event_type: str, data: dict) -> None:
    """
    Append a structured trade event to the JSONL trade log file.
    Useful for post-trade analysis and audit trail.

    event_type examples:
        "SIGNAL_GENERATED", "ORDER_PLACED", "ORDER_FAILED",
        "POSITION_OPENED", "POSITION_CLOSED", "DRY_RUN_ORDER"
    """
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        **data,
    }
    try:
        with open(TRADE_LOG_FILE, "a") as f:
            f.write(json.dumps(record) + "\n")
    except IOError as e:
        logging.getLogger(__name__).warning(f"Could not write to trade log: {e}")


def print_banner() -> None:
    """Print startup banner."""
    lines = [
        "",
        "╔══════════════════════════════════════════════════════╗",
        "║    SuperTrend Options Bot  |  Powered by Upstox      ║",
        "║    NIFTY 10m + BANKNIFTY 8m  |  NRML Positions       ║",
        "╚══════════════════════════════════════════════════════╝",
        "",
    ]
    for line in lines:
        print(line)
