"""
order_manager.py — Place, close, and query NRML orders via Upstox API v3.

Product type 'D' = Delivery = NRML for F&O segments.
All orders are MARKET orders (no limit chasing on signals).
"""

import uuid
import requests
from typing import Optional
from auth import get_auth_headers
from config import (
    UPSTOX_BASE_URL,
    PRODUCT_NRML,
    ORDER_TYPE_MARKET,
    DRY_RUN,
    LOT_SIZES,
)
from logger import get_logger, log_trade_event
import position_manager as pm
from notifier import notify_order_placed, notify_position_closed, notify_error

log = get_logger(__name__)

_ORDER_ENDPOINT = f"{UPSTOX_BASE_URL}/v3/order/place"
_POSITIONS_ENDPOINT = f"{UPSTOX_BASE_URL}/v2/portfolio/positions"


# ─── Raw Order Placement ──────────────────────────────────────────────────────

def _place_raw_order(
    instrument_key: str,
    qty: int,
    transaction_type: str,  # "BUY" or "SELL"
    tag: str = "supertrend_bot",
) -> Optional[str]:
    """
    Place a market NRML order via Upstox v3 API.
    Returns the order_id on success, None on failure.
    """
    payload = {
        "quantity": qty,
        "product": PRODUCT_NRML,          # 'D' = NRML
        "validity": "DAY",
        "price": 0,                        # 0 = market order
        "tag": tag,
        "instrument_token": instrument_key,
        "order_type": ORDER_TYPE_MARKET,
        "transaction_type": transaction_type,
        "disclosed_quantity": 0,
        "trigger_price": 0,
        "is_amo": False,
    }

    try:
        resp = requests.post(
            _ORDER_ENDPOINT,
            headers=get_auth_headers(),
            json=payload,
            timeout=15,
        )
        data = resp.json()

        if resp.status_code in (200, 201) and data.get("status") == "success":
            order_id = data["data"]["order_id"]
            log.info(f"✅ Order placed: {transaction_type} {qty} x {instrument_key} | ID: {order_id}")
            log_trade_event("ORDER_PLACED", {
                "order_id": order_id,
                "instrument_key": instrument_key,
                "qty": qty,
                "transaction_type": transaction_type,
            })
            return order_id
        else:
            err = data.get("errors") or data.get("message") or str(data)
            log.error(f"Order failed ({resp.status_code}): {err}")
            log_trade_event("ORDER_FAILED", {
                "instrument_key": instrument_key,
                "qty": qty,
                "transaction_type": transaction_type,
                "error": str(err),
            })
            notify_error("Order placement", str(err))
            return None

    except requests.RequestException as e:
        log.error(f"Network error placing order: {e}")
        notify_error("Network error in order", str(e))
        return None


# ─── Buy / Close Helpers ──────────────────────────────────────────────────────

def buy_option(option_info: dict) -> Optional[str]:
    """
    Enter a new option position (BUY).

    option_info: dict returned by options_selector.select_option_for_signal()
    Returns order_id or None.
    """
    symbol       = option_info["symbol"]
    instrument_key = option_info["instrument_key"]
    qty          = option_info["qty"]
    strike       = option_info["strike"]
    option_type  = option_info["option_type"]
    expiry       = option_info["expiry"]
    entry_ltp    = option_info["ltp"]

    if DRY_RUN:
        fake_order_id = f"DRYRUN-{uuid.uuid4().hex[:8].upper()}"
        log.info(
            f"🔸 DRY RUN — Would BUY {qty} x {symbol} {strike}{option_type} "
            f"exp={expiry} @ ~₹{entry_ltp:.2f}  [order_id={fake_order_id}]"
        )
        log_trade_event("DRY_RUN_ORDER", {
            "action": "BUY",
            "symbol": symbol,
            "strike": strike,
            "option_type": option_type,
            "expiry": expiry,
            "qty": qty,
            "estimated_price": entry_ltp,
            "order_id": fake_order_id,
        })
        notify_order_placed(symbol, option_type, strike, expiry, qty, "BUY", fake_order_id, dry_run=True)
        # Still track position for state management in dry-run
        pm.open_position(
            symbol, option_type, strike, expiry,
            instrument_key, qty, option_info["lots"],
            entry_ltp, fake_order_id,
        )
        return fake_order_id

    # Live order
    order_id = _place_raw_order(instrument_key, qty, "BUY", tag="st_entry")
    if order_id:
        notify_order_placed(symbol, option_type, strike, expiry, qty, "BUY", order_id, dry_run=False)
        pm.open_position(
            symbol, option_type, strike, expiry,
            instrument_key, qty, option_info["lots"],
            entry_ltp, order_id,
        )
    return order_id


def close_option(symbol: str, exit_price: float) -> Optional[str]:
    """
    Exit an existing option position (SELL to close).
    Reads the position from position_manager and places a SELL order.
    Returns exit order_id or None.
    """
    pos = pm.get_position(symbol)
    if not pos or not pos.get("active"):
        log.warning(f"close_option called for {symbol} but no active position found.")
        return None

    instrument_key = pos["instrument_key"]
    qty            = pos["qty"]
    strike         = pos["strike"]
    option_type    = pos["option_type"]
    expiry         = pos["expiry"]
    entry_price    = pos["entry_price"]

    pnl = (exit_price - entry_price) * qty

    if DRY_RUN:
        fake_order_id = f"DRYRUN-{uuid.uuid4().hex[:8].upper()}"
        log.info(
            f"🔸 DRY RUN — Would SELL {qty} x {symbol} {strike}{option_type} "
            f"@ ~₹{exit_price:.2f}  P&L=₹{pnl:,.2f}  [order_id={fake_order_id}]"
        )
        log_trade_event("DRY_RUN_ORDER", {
            "action": "SELL",
            "symbol": symbol,
            "strike": strike,
            "option_type": option_type,
            "expiry": expiry,
            "qty": qty,
            "estimated_price": exit_price,
            "pnl": pnl,
            "order_id": fake_order_id,
        })
        notify_position_closed(symbol, option_type, strike, entry_price, exit_price, qty, pnl)
        pm.close_position(symbol, exit_price, fake_order_id)
        return fake_order_id

    # Live order
    order_id = _place_raw_order(instrument_key, qty, "SELL", tag="st_exit")
    if order_id:
        notify_position_closed(symbol, option_type, strike, entry_price, exit_price, qty, pnl)
        pm.close_position(symbol, exit_price, order_id)
    return order_id


# ─── Upstox Live Position Reconciliation ─────────────────────────────────────

def get_live_positions() -> list:
    """
    Fetch current F&O positions from Upstox (for reconciliation / P&L check).
    Returns list of position dicts.
    """
    try:
        resp = requests.get(
            _POSITIONS_ENDPOINT,
            headers=get_auth_headers(),
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("data", {}).get("day", []) + data.get("data", {}).get("net", [])
    except (requests.RequestException, KeyError) as e:
        log.error(f"Failed to fetch live positions: {e}")
        return []


def print_live_positions() -> None:
    """Log all live positions from Upstox for monitoring."""
    positions = get_live_positions()
    if not positions:
        log.info("No live positions from Upstox.")
        return

    log.info("── Live Upstox Positions ──────────────────────────────")
    for p in positions:
        sym = p.get("tradingsymbol", "?")
        qty = p.get("quantity", 0)
        pnl = p.get("pnl", 0)
        avg = p.get("average_price", 0)
        log.info(f"  {sym:30s}  qty={qty:4d}  avg=₹{avg:,.2f}  P&L=₹{pnl:,.2f}")
    log.info("──────────────────────────────────────────────────────")
