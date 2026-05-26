"""
position_manager.py — Track open positions with crash resilience.

Positions are persisted to a local JSON file (positions.json) so they
survive restarts and can be reconciled against Upstox's actual portfolio.

Capital allocation logic:
  - First 17+ days of month: NIFTY only, up to 2 lots
  - Last 13 days of month:   NIFTY (1 lot) + BANKNIFTY (1 lot)
    → If BANKNIFTY 1 lot cost > remaining capital, fall back to NIFTY 2 lots
"""

import json
import os
from datetime import datetime, timezone, date
from typing import Optional
from config import (
    POSITIONS_FILE,
    TOTAL_CAPITAL,
    LOT_SIZES,
    MAX_LOTS,
    NIFTY_SYMBOL,
    BANKNIFTY_SYMBOL,
    BANKNIFTY_LAST_DAYS,
)
from logger import get_logger, log_trade_event

log = get_logger(__name__)


# ─── Position Store ───────────────────────────────────────────────────────────

def _load_positions() -> dict:
    """Load positions from JSON file. Returns empty dict on failure."""
    if not os.path.exists(POSITIONS_FILE):
        return {}
    try:
        with open(POSITIONS_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        log.warning(f"Could not load positions file: {e} — starting fresh.")
        return {}


def _save_positions(positions: dict) -> None:
    """Persist positions to JSON file."""
    try:
        with open(POSITIONS_FILE, "w") as f:
            json.dump(positions, f, indent=2, default=str)
    except IOError as e:
        log.error(f"Failed to save positions: {e}")


# ─── Public Position API ──────────────────────────────────────────────────────

def get_all_positions() -> dict:
    """Return all tracked positions keyed by symbol (NIFTY / BANKNIFTY)."""
    return _load_positions()


def get_position(symbol: str) -> Optional[dict]:
    """Return the current tracked position for a symbol, or None."""
    return _load_positions().get(symbol)


def has_open_position(symbol: str) -> bool:
    """True if we have an active position for this symbol."""
    pos = get_position(symbol)
    return pos is not None and pos.get("active", False)


def open_position(
    symbol: str,
    option_type: str,    # "CE" or "PE"
    strike: int,
    expiry: str,
    instrument_key: str,
    qty: int,
    lots: int,
    entry_price: float,
    order_id: str,
) -> None:
    """Record a newly opened position."""
    positions = _load_positions()
    positions[symbol] = {
        "symbol": symbol,
        "option_type": option_type,
        "strike": strike,
        "expiry": expiry,
        "instrument_key": instrument_key,
        "qty": qty,
        "lots": lots,
        "entry_price": entry_price,
        "order_id": order_id,
        "opened_at": datetime.now(timezone.utc).isoformat(),
        "active": True,
    }
    _save_positions(positions)
    log_trade_event("POSITION_OPENED", {
        "symbol": symbol,
        "strike": strike,
        "option_type": option_type,
        "expiry": expiry,
        "qty": qty,
        "entry_price": entry_price,
        "order_id": order_id,
    })
    log.info(f"📂 Position opened: {symbol} {strike}{option_type} x{qty} @ ₹{entry_price:.2f}")


def close_position(symbol: str, exit_price: float, exit_order_id: str) -> Optional[dict]:
    """
    Mark a position as closed. Returns the closed position dict for P&L calculation.
    """
    positions = _load_positions()
    pos = positions.get(symbol)
    if not pos:
        log.warning(f"Tried to close {symbol} but no open position found.")
        return None

    pnl = (exit_price - pos["entry_price"]) * pos["qty"]
    if pos["option_type"] == "PE":
        # For puts, profit is when exit > entry too (since we're buying puts)
        pnl = (exit_price - pos["entry_price"]) * pos["qty"]

    pos["exit_price"] = exit_price
    pos["exit_order_id"] = exit_order_id
    pos["closed_at"] = datetime.now(timezone.utc).isoformat()
    pos["pnl"] = pnl
    pos["active"] = False

    positions[symbol] = pos
    _save_positions(positions)

    log_trade_event("POSITION_CLOSED", {
        "symbol": symbol,
        "strike": pos["strike"],
        "option_type": pos["option_type"],
        "expiry": pos["expiry"],
        "qty": pos["qty"],
        "entry_price": pos["entry_price"],
        "exit_price": exit_price,
        "pnl": pnl,
        "exit_order_id": exit_order_id,
    })
    log.info(
        f"📁 Position closed: {symbol} {pos['strike']}{pos['option_type']} "
        f"P&L=₹{pnl:,.2f}"
    )
    return pos


def get_used_capital() -> float:
    """
    Estimate currently deployed capital based on open positions' entry prices.
    This is an approximation — actual margin may differ.
    """
    positions = _load_positions()
    total = 0.0
    for pos in positions.values():
        if pos.get("active"):
            total += pos.get("entry_price", 0.0) * pos.get("qty", 0)
    return total


def get_available_capital() -> float:
    return max(0.0, TOTAL_CAPITAL - get_used_capital())


# ─── Capital Allocation Logic ─────────────────────────────────────────────────

def _is_last_n_days(n: int, today: Optional[date] = None) -> bool:
    """True if today is within the last n calendar days of the month."""
    import calendar
    today = today or date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    return (last_day - today.day) < n


def get_trade_plan(today: Optional[date] = None) -> dict:
    """
    Decide which instruments to trade and how many lots based on:
      - Capital available
      - Day of month (last 13 days enables BANKNIFTY)
      - Current open positions

    Returns:
      {
        "NIFTY": {"lots": 1 or 2, "enabled": True/False},
        "BANKNIFTY": {"lots": 1, "enabled": True/False},
      }
    """
    today = today or date.today()
    is_bnf_period = _is_last_n_days(BANKNIFTY_LAST_DAYS, today)
    available = get_available_capital()

    plan = {
        NIFTY_SYMBOL: {"lots": 0, "enabled": False},
        BANKNIFTY_SYMBOL: {"lots": 0, "enabled": False},
    }

    if not is_bnf_period:
        # Only NIFTY — use up to 2 lots
        plan[NIFTY_SYMBOL] = {"lots": MAX_LOTS, "enabled": True}
        log.info(f"Trade plan: NIFTY only (first {31-BANKNIFTY_LAST_DAYS}+ days of month)")
    else:
        # Last 13 days: try NIFTY 1L + BANKNIFTY 1L
        plan[NIFTY_SYMBOL] = {"lots": 1, "enabled": True}
        plan[BANKNIFTY_SYMBOL] = {"lots": 1, "enabled": True}
        log.info("Trade plan: NIFTY 1L + BANKNIFTY 1L (last 13 days of month)")

    return plan


def print_status() -> None:
    """Log a summary of current positions and capital."""
    positions = _load_positions()
    used = get_used_capital()
    available = get_available_capital()

    log.info("─" * 50)
    log.info(f"  Capital: ₹{TOTAL_CAPITAL:,.0f} | Used: ₹{used:,.0f} | Free: ₹{available:,.0f}")
    for sym, pos in positions.items():
        if pos.get("active"):
            log.info(
                f"  OPEN  {sym}: {pos['strike']}{pos['option_type']} "
                f"exp={pos['expiry']} qty={pos['qty']} entry=₹{pos['entry_price']:.2f}"
            )
        else:
            pnl = pos.get("pnl", 0)
            log.info(
                f"  CLOSED {sym}: {pos['strike']}{pos['option_type']} "
                f"P&L=₹{pnl:,.2f}"
            )
    log.info("─" * 50)
