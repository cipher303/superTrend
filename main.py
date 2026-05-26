"""
main.py — Entry point for the SuperTrend Options Trading Bot.

Usage:
    python main.py              # Run live (reads DRY_RUN from .env)
    DRY_RUN=true python main.py # Force dry-run
    python main.py --status     # Print current positions and exit
    python main.py --test-signal NIFTY   # Run one strategy cycle immediately and exit
    python main.py --test-signal BANKNIFTY
"""

import sys
from logger import print_banner, get_logger
from auth import require_valid_token
from config import DRY_RUN, NIFTY_SYMBOL, BANKNIFTY_SYMBOL
from position_manager import print_status
from order_manager import print_live_positions

log = get_logger("main")


def main() -> None:
    print_banner()

    args = sys.argv[1:]

    # ── --status: print positions and exit ───────────────────────────────────
    if "--status" in args:
        require_valid_token()
        log.info("── Local Tracked Positions ────────────────────────")
        print_status()
        log.info("── Live Upstox Positions ──────────────────────────")
        print_live_positions()
        return

    # ── --test-signal: run one strategy cycle for quick testing ──────────────
    if "--test-signal" in args:
        idx = args.index("--test-signal")
        symbol = args[idx + 1].upper() if idx + 1 < len(args) else NIFTY_SYMBOL
        if symbol not in (NIFTY_SYMBOL, BANKNIFTY_SYMBOL):
            print(f"Unknown symbol: {symbol}. Use NIFTY or BANKNIFTY.")
            sys.exit(1)
        require_valid_token()
        log.info(f"Running single test cycle for {symbol} (DRY_RUN={DRY_RUN})...")
        from strategy import on_nifty_candle_close, on_banknifty_candle_close
        if symbol == NIFTY_SYMBOL:
            on_nifty_candle_close()
        else:
            on_banknifty_candle_close()
        return

    # ── Normal: start the scheduler ──────────────────────────────────────────
    log.info(f"Mode: {'🔸 DRY RUN (no real orders)' if DRY_RUN else '🔴 LIVE TRADING'}")
    log.info("Validating Upstox access token...")

    require_valid_token()

    log.info("Starting scheduler loop. Press Ctrl+C to stop.")
    print_status()

    from scheduler import run_event_loop
    run_event_loop()


if __name__ == "__main__":
    main()
