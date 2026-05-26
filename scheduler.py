"""
scheduler.py — Time-based trigger for strategy execution.

Candle close schedule (IST):
  NIFTY    (10m): fires at 09:25, 09:35, 09:45 … 15:25
  BANKNIFTY (8m): fires at 09:23, 09:31, 09:39 … 15:27

Both start from market open (09:15) and fire when minutes_since_open
is a multiple of the timeframe. The loop runs every 30 seconds and
checks whether each strategy is due.
"""

import time
import pytz
from datetime import datetime, time as dtime
from strategy import on_nifty_candle_close, on_banknifty_candle_close, print_portfolio_status
from notifier import notify_market_close, notify_startup
from config import (
    MARKET_OPEN_HOUR, MARKET_OPEN_MINUTE,
    MARKET_CLOSE_HOUR, MARKET_CLOSE_MINUTE,
    NIFTY_TIMEFRAME, BANKNIFTY_TIMEFRAME,
    TOTAL_CAPITAL, DRY_RUN,
)
from logger import get_logger

log = get_logger(__name__)

IST = pytz.timezone("Asia/Kolkata")

# Track last fired minute to avoid double-firing
_last_nifty_minute: int = -1
_last_bnf_minute: int = -1


def _now_ist() -> datetime:
    return datetime.now(IST)


def _market_open_minutes() -> int:
    """Market open time as minutes since midnight."""
    return MARKET_OPEN_HOUR * 60 + MARKET_OPEN_MINUTE


def _market_close_minutes() -> int:
    """Market close time as minutes since midnight."""
    return MARKET_CLOSE_HOUR * 60 + MARKET_CLOSE_MINUTE


def _current_minutes() -> int:
    now = _now_ist()
    return now.hour * 60 + now.minute


def is_market_open() -> bool:
    cur = _current_minutes()
    return _market_open_minutes() <= cur < _market_close_minutes()


def is_market_day() -> bool:
    """Returns True if today is Mon–Fri (basic weekday check)."""
    return _now_ist().weekday() < 5  # 0=Mon … 4=Fri


def _should_fire_nifty(current_min: int) -> bool:
    """
    Fire at each 10m candle close: 09:25, 09:35, … 15:25
    i.e. minutes_since_open is a multiple of 10 AND >= 10.
    """
    global _last_nifty_minute
    since_open = current_min - _market_open_minutes()
    if since_open >= NIFTY_TIMEFRAME and since_open % NIFTY_TIMEFRAME == 0:
        if current_min != _last_nifty_minute:
            _last_nifty_minute = current_min
            return True
    return False


def _should_fire_banknifty(current_min: int) -> bool:
    """
    Fire at each 8m candle close: 09:23, 09:31, 09:39 … 15:27
    i.e. minutes_since_open is a multiple of 8 AND >= 8.
    """
    global _last_bnf_minute
    since_open = current_min - _market_open_minutes()
    if since_open >= BANKNIFTY_TIMEFRAME and since_open % BANKNIFTY_TIMEFRAME == 0:
        if current_min != _last_bnf_minute:
            _last_bnf_minute = current_min
            return True
    return False


def run_event_loop() -> None:
    """
    Main scheduling loop.
    Runs every 30 seconds, dispatches strategy calls at candle closes.
    """
    log.info("🕐 Scheduler started. Waiting for market open (09:15 IST)...")
    notify_startup(DRY_RUN, TOTAL_CAPITAL)

    market_was_open = False

    while True:
        try:
            now = _now_ist()
            cur_min = now.hour * 60 + now.minute

            if not is_market_day():
                log.info(f"Weekend/holiday ({now.strftime('%A')}) — sleeping 60s.")
                time.sleep(60)
                continue

            if not is_market_open():
                if market_was_open:
                    # Transition: market just closed
                    log.info("📴 Market closed. Final portfolio status:")
                    print_portfolio_status()
                    notify_market_close()
                    market_was_open = False
                else:
                    next_open = now.replace(hour=MARKET_OPEN_HOUR, minute=MARKET_OPEN_MINUTE,
                                            second=0, microsecond=0)
                    if now > next_open:
                        # Already past close — wait for tomorrow
                        log.debug("After market hours — sleeping 5 minutes.")
                        time.sleep(300)
                    else:
                        wait_sec = (next_open - now).seconds
                        log.info(f"Pre-market — opens in {wait_sec // 60}m {wait_sec % 60}s.")
                        time.sleep(min(60, wait_sec))
                continue

            # Market is open
            market_was_open = True

            # ── NIFTY 10m trigger ─────────────────────────────────────────
            if _should_fire_nifty(cur_min):
                log.info(
                    f"⏰ NIFTY 10m candle closed at "
                    f"{now.strftime('%H:%M')} IST — running strategy."
                )
                on_nifty_candle_close()

            # ── BANKNIFTY 8m trigger ──────────────────────────────────────
            if _should_fire_banknifty(cur_min):
                log.info(
                    f"⏰ BANKNIFTY 8m candle closed at "
                    f"{now.strftime('%H:%M')} IST — running strategy."
                )
                on_banknifty_candle_close()

            # Status heartbeat every hour
            if now.second < 30 and now.minute % 60 == 0:
                log.info(f"💓 Heartbeat {now.strftime('%H:%M')}")
                print_portfolio_status()

            time.sleep(30)

        except KeyboardInterrupt:
            log.info("⛔ Scheduler stopped by user.")
            break
        except Exception as e:
            log.exception(f"Unexpected scheduler error: {e}")
            time.sleep(30)  # Recover and retry
