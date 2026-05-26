"""
strategy.py — Core trading logic for NIFTY (10m) and BANKNIFTY (8m).

Signal → Decision → Option Selection → Order flow:

  BUY signal:
    1. Close any open SELL (PUT) position for the symbol
    2. If no open CALL: buy ATM/nearest-OTM CALL (CE)

  SELL signal:
    1. Close any open BUY (CALL) position for the symbol
    2. If no open PUT: buy ATM/nearest-OTM PUT (PE)

  No signal:
    Hold existing position (multi-day carry via NRML).
"""

from typing import Optional
from config import NIFTY_SYMBOL, BANKNIFTY_SYMBOL
from market_data import get_nifty_candles, get_banknifty_candles, get_nifty_ltp, get_banknifty_ltp
from supertrend import compute_supertrend, get_latest_signal
from options_selector import (
    select_option_for_signal,
    is_banknifty_trading_day,
    is_nifty_expiry_day,
    is_banknifty_expiry_day,
)
from position_manager import (
    has_open_position,
    get_position,
    get_available_capital,
    get_trade_plan,
    print_status,
)
from order_manager import buy_option, close_option
from notifier import notify_signal, notify_error
from logger import get_logger

log = get_logger(__name__)


# ─── Single Symbol Strategy Run ───────────────────────────────────────────────

def run_strategy_for_symbol(symbol: str, lots: int) -> None:
    """
    Execute one strategy cycle for a given symbol.
    Called at each candle close (10m for NIFTY, 8m for BANKNIFTY).
    """
    log.info(f"━━ Running strategy: {symbol} ({lots} lots) ━━")

    # ── 1. Fetch OHLC candles ─────────────────────────────────────────────────
    if symbol == NIFTY_SYMBOL:
        df = get_nifty_candles()
    else:
        df = get_banknifty_candles()

    if df is None or df.empty:
        log.error(f"No candle data for {symbol} — skipping cycle.")
        notify_error(f"{symbol} strategy", "No candle data returned from Upstox.")
        return

    # ── 2. Compute SuperTrend ─────────────────────────────────────────────────
    df = compute_supertrend(df)
    result = get_latest_signal(df)

    signal    = result["signal"]    # "BUY", "SELL", or None
    trend     = result["trend"]     # 1 or -1
    close_px  = result["close"]     # last close
    st_level  = result["st_level"]  # supertrend line value

    log.info(
        f"  {symbol} | close=₹{close_px:,.2f} | trend={'▲ bullish' if trend == 1 else '▼ bearish'} "
        f"| ST={st_level:,.2f} | signal={signal or 'none'}"
    )

    if signal is None:
        log.info(f"  No new signal for {symbol} — holding position.")
        return

    # ── 3. Get index LTP for option strike selection ──────────────────────────
    if symbol == NIFTY_SYMBOL:
        index_ltp = get_nifty_ltp()
    else:
        index_ltp = get_banknifty_ltp()

    if index_ltp is None:
        log.error(f"Could not fetch {symbol} LTP — skipping order.")
        return

    # ── 4. Notify signal ──────────────────────────────────────────────────────
    prev_trend = -trend   # opposite of current = what it was before
    timeframe  = 10 if symbol == NIFTY_SYMBOL else 8
    notify_signal(symbol, signal, prev_trend, trend, timeframe, close_px)

    # ── 5. Close opposite position if open ───────────────────────────────────
    existing = get_position(symbol)
    if existing and existing.get("active"):
        existing_type = existing["option_type"]
        expected_type = "CE" if signal == "BUY" else "PE"
        if existing_type != expected_type:
            # Opposite position is open — close it first
            log.info(
                f"  Closing existing {existing_type} position before entering {expected_type}."
            )
            # Use current option LTP as approximate exit price
            from options_selector import get_option_ltp
            exit_px = get_option_ltp(existing["instrument_key"]) or existing["entry_price"]
            close_option(symbol, exit_px)
        else:
            # Same direction already open — no action needed
            log.info(
                f"  Already holding {existing_type} for {symbol} in same direction. "
                "No new entry."
            )
            return

    # ── 6. Select option and enter ────────────────────────────────────────────
    available = get_available_capital()
    option_info = select_option_for_signal(
        symbol=symbol,
        signal=signal,
        index_ltp=index_ltp,
        lots=lots,
        available_capital=available,
    )

    if option_info is None:
        log.warning(f"  Could not select a valid option for {symbol} {signal} — skipping.")
        return

    log.info(
        f"  Entering: {symbol} {option_info['strike']}{option_info['option_type']} "
        f"exp={option_info['expiry']} qty={option_info['qty']} @ ~₹{option_info['ltp']:.2f}"
    )
    buy_option(option_info)


# ─── NIFTY Candle-Close Handler ───────────────────────────────────────────────

def on_nifty_candle_close() -> None:
    """Called every 10 minutes at NIFTY candle close."""
    from datetime import date
    today = date.today()

    plan = get_trade_plan(today)
    nifty_plan = plan[NIFTY_SYMBOL]

    if not nifty_plan["enabled"]:
        log.info("NIFTY not scheduled for today — skipping.")
        return

    # Guard: skip if today is expiry day (handled by options_selector automatically,
    # but log it clearly)
    if is_nifty_expiry_day(today):
        log.info(
            "⚠️  Today is NIFTY expiry day — using NEXT TUESDAY's expiry for new entries."
        )

    try:
        run_strategy_for_symbol(NIFTY_SYMBOL, nifty_plan["lots"])
    except Exception as e:
        log.exception(f"Unexpected error in NIFTY strategy: {e}")
        notify_error("NIFTY strategy crash", str(e))


# ─── BANKNIFTY Candle-Close Handler ──────────────────────────────────────────

def on_banknifty_candle_close() -> None:
    """Called every 8 minutes at BANKNIFTY candle close."""
    from datetime import date
    today = date.today()

    # Only trade BANKNIFTY in last 13 days of month
    if not is_banknifty_trading_day(today):
        log.debug("BANKNIFTY: not in last-13-days window — skipping.")
        return

    plan = get_trade_plan(today)
    bnf_plan = plan[BANKNIFTY_SYMBOL]

    if not bnf_plan["enabled"]:
        log.info("BANKNIFTY not in trade plan for today — skipping.")
        return

    if is_banknifty_expiry_day(today):
        log.info(
            "⚠️  Today is BANKNIFTY expiry day — using NEXT MONTH's expiry for new entries."
        )

    try:
        run_strategy_for_symbol(BANKNIFTY_SYMBOL, bnf_plan["lots"])
    except Exception as e:
        log.exception(f"Unexpected error in BANKNIFTY strategy: {e}")
        notify_error("BANKNIFTY strategy crash", str(e))


# ─── Status Summary ───────────────────────────────────────────────────────────

def print_portfolio_status() -> None:
    """Print capital and open positions summary."""
    print_status()
