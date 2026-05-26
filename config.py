"""
config.py — Central configuration for SuperTrend trading bot.
All constants loaded from environment variables via .env file.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ─── Upstox API ───────────────────────────────────────────────────────────────
UPSTOX_API_KEY: str = os.getenv("UPSTOX_API_KEY", "")
UPSTOX_API_SECRET: str = os.getenv("UPSTOX_API_SECRET", "")
UPSTOX_ACCESS_TOKEN: str = os.getenv("UPSTOX_ACCESS_TOKEN", "")
UPSTOX_BASE_URL: str = "https://api.upstox.com"

# ─── Telegram ─────────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")

# ─── Capital & Risk ───────────────────────────────────────────────────────────
TOTAL_CAPITAL: float = float(os.getenv("TOTAL_CAPITAL", "60000"))
MAX_LOTS: int = 2                        # Max lots per instrument

# ─── Instruments ──────────────────────────────────────────────────────────────
NIFTY_INDEX_KEY: str = "NSE_INDEX|Nifty 50"
BANKNIFTY_INDEX_KEY: str = "NSE_INDEX|Nifty Bank"

NIFTY_SYMBOL: str = "NIFTY"
BANKNIFTY_SYMBOL: str = "BANKNIFTY"

# Lot sizes (effective January 2026 per NSE/SEBI revision)
LOT_SIZES: dict = {
    "NIFTY": 65,
    "BANKNIFTY": 30,
}

# Strike price increment (step to the nearest valid strike)
STRIKE_STEP: dict = {
    "NIFTY": 50,
    "BANKNIFTY": 100,
}

# ─── SuperTrend Parameters ────────────────────────────────────────────────────
SUPERTREND_ATR_PERIOD: int = 10
SUPERTREND_MULTIPLIER: float = 3.0
# RMA = Wilder's Moving Average (ta.atr in Pine Script) — do not change
SUPERTREND_USE_RMA: bool = True

# ─── Timeframes (minutes) ─────────────────────────────────────────────────────
NIFTY_TIMEFRAME: int = 10     # Resample from 5m → 10m
BANKNIFTY_TIMEFRAME: int = 8  # Resample from 1m → 8m

# How many completed candles to keep for indicator calculation
CANDLE_LOOKBACK: int = 100     # Need at least ATR_PERIOD + safety buffer

# ─── Market Hours (IST) ───────────────────────────────────────────────────────
MARKET_OPEN_HOUR: int = 9
MARKET_OPEN_MINUTE: int = 15
MARKET_CLOSE_HOUR: int = 15
MARKET_CLOSE_MINUTE: int = 30

# ─── Expiry Rules (NEW: Tuesday expiry) ───────────────────────────────────────
# NIFTY  : weekly expiry every Tuesday; monthly = last Tuesday of month
# BANKNIFTY: monthly expiry = last Tuesday of month (no weekly)
NIFTY_EXPIRY_WEEKDAY: int = 1    # 0=Mon, 1=Tue, 2=Wed, 3=Thu, 4=Fri
BANKNIFTY_EXPIRY_WEEKDAY: int = 1

# In the last N days of the month, enable BANKNIFTY trading
BANKNIFTY_LAST_DAYS: int = 13

# ─── Trading Mode ─────────────────────────────────────────────────────────────
DRY_RUN: bool = os.getenv("DRY_RUN", "true").lower() == "true"

# Upstox product code for NRML (carry overnight)
PRODUCT_NRML: str = "D"         # 'D' = Delivery/NRML in Upstox API
ORDER_TYPE_MARKET: str = "MARKET"

# ─── File Paths ───────────────────────────────────────────────────────────────
POSITIONS_FILE: str = "positions.json"   # Crash-resilient position store
TRADE_LOG_FILE: str = "trade_log.jsonl"  # Append-only trade journal
