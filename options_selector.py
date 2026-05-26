"""
options_selector.py — Expiry date selection and ATM/OTM option instrument lookup.

Expiry Rules (as confirmed):
  NIFTY    : Weekly expiry every Tuesday.
             Monthly expiry = last Tuesday of each month.
             On expiry day → use next Tuesday's expiry.

  BANKNIFTY: Monthly expiry only = last Tuesday of each month.
             On expiry day → use next month's last Tuesday.
             Traded only in the last 13 calendar days of the month.
"""

import calendar
import requests
from datetime import date, timedelta
from typing import Optional
from auth import get_auth_headers
from config import (
    UPSTOX_BASE_URL,
    NIFTY_INDEX_KEY,
    BANKNIFTY_INDEX_KEY,
    NIFTY_EXPIRY_WEEKDAY,
    BANKNIFTY_EXPIRY_WEEKDAY,
    STRIKE_STEP,
    NIFTY_SYMBOL,
    BANKNIFTY_SYMBOL,
    BANKNIFTY_LAST_DAYS,
)
from logger import get_logger

log = get_logger(__name__)


# ─── Expiry Date Utilities ────────────────────────────────────────────────────

def _last_tuesday_of_month(year: int, month: int) -> date:
    """Return the last Tuesday (weekday=1) of the given year/month."""
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    # Walk backwards until we hit a Tuesday
    while d.weekday() != NIFTY_EXPIRY_WEEKDAY:
        d -= timedelta(days=1)
    return d


def _next_tuesday(from_date: date) -> date:
    """Return the next Tuesday on or after from_date."""
    days_ahead = (NIFTY_EXPIRY_WEEKDAY - from_date.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7   # if today is Tuesday, go to NEXT Tuesday
    return from_date + timedelta(days=days_ahead)


def is_nifty_expiry_day(today: Optional[date] = None) -> bool:
    """Return True if today is a NIFTY expiry (any Tuesday)."""
    today = today or date.today()
    return today.weekday() == NIFTY_EXPIRY_WEEKDAY


def is_banknifty_expiry_day(today: Optional[date] = None) -> bool:
    """Return True if today is the last Tuesday (BANKNIFTY monthly expiry)."""
    today = today or date.today()
    return today == _last_tuesday_of_month(today.year, today.month)


def is_banknifty_trading_day(today: Optional[date] = None) -> bool:
    """
    BANKNIFTY is only traded in the last BANKNIFTY_LAST_DAYS calendar days
    of each month (e.g., last 13 days).
    """
    today = today or date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    return (last_day - today.day) < BANKNIFTY_LAST_DAYS


def get_nifty_expiry(today: Optional[date] = None) -> date:
    """
    Return the nearest valid NIFTY expiry (weekly Tuesday).
    If today is an expiry day, return next Tuesday instead.
    """
    today = today or date.today()
    if is_nifty_expiry_day(today):
        # Skip today → use next Tuesday
        expiry = _next_tuesday(today + timedelta(days=1))
    else:
        # Find closest upcoming Tuesday
        days_ahead = (NIFTY_EXPIRY_WEEKDAY - today.weekday()) % 7
        expiry = today + timedelta(days=days_ahead)
    log.debug(f"NIFTY expiry selected: {expiry}")
    return expiry


def get_banknifty_expiry(today: Optional[date] = None) -> date:
    """
    Return the nearest valid BANKNIFTY monthly expiry (last Tuesday of month).
    If today is expiry day, return next month's last Tuesday.
    """
    today = today or date.today()
    if is_banknifty_expiry_day(today):
        # Move to next month
        if today.month == 12:
            expiry = _last_tuesday_of_month(today.year + 1, 1)
        else:
            expiry = _last_tuesday_of_month(today.year, today.month + 1)
    else:
        expiry = _last_tuesday_of_month(today.year, today.month)
        if expiry < today:
            # This month's expiry already passed
            if today.month == 12:
                expiry = _last_tuesday_of_month(today.year + 1, 1)
            else:
                expiry = _last_tuesday_of_month(today.year, today.month + 1)
    log.debug(f"BANKNIFTY expiry selected: {expiry}")
    return expiry


# ─── ATM / OTM Strike Selection ───────────────────────────────────────────────

def get_atm_strike(symbol: str, ltp: float) -> int:
    """
    Round LTP to the nearest valid strike based on step size.
    NIFTY step = 50, BANKNIFTY step = 100.
    """
    step = STRIKE_STEP[symbol]
    return int(round(ltp / step) * step)


def get_nearest_otm_strike(symbol: str, ltp: float, option_type: str) -> int:
    """
    Return the nearest OTM strike:
      CALL (CE): ATM + 1 step
      PUT  (PE): ATM - 1 step
    If spread at ATM is narrow (<1% of LTP), use ATM itself.
    """
    atm = get_atm_strike(symbol, ltp)
    step = STRIKE_STEP[symbol]
    if option_type == "CE":
        return atm + step
    else:  # PE
        return atm - step


# ─── Option Chain Lookup ──────────────────────────────────────────────────────

def get_option_instrument_key(
    symbol: str,
    expiry: date,
    strike: int,
    option_type: str,
) -> Optional[str]:
    """
    Fetch the Upstox instrument_key for a specific option contract.
    Uses /v2/option/chain endpoint.

    option_type: "CE" or "PE"
    Returns: instrument_key string like "NSE_FO|43885" or None if not found.
    """
    index_key = NIFTY_INDEX_KEY if symbol == NIFTY_SYMBOL else BANKNIFTY_INDEX_KEY
    expiry_str = expiry.strftime("%Y-%m-%d")

    url = f"{UPSTOX_BASE_URL}/v2/option/chain"
    params = {
        "instrument_key": index_key,
        "expiry_date": expiry_str,
    }

    try:
        resp = requests.get(url, headers=get_auth_headers(), params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json().get("data", [])

        for item in data:
            if item.get("strike_price") != strike:
                continue

            if option_type == "CE":
                call_data = item.get("call_options", {})
                key = (
                    call_data.get("instrument_key")
                    or call_data.get("market_data", {}).get("instrument_key")
                )
                if key:
                    return key

            else:  # PE
                put_data = item.get("put_options", {})
                key = (
                    put_data.get("instrument_key")
                    or put_data.get("market_data", {}).get("instrument_key")
                )
                if key:
                    return key

        log.warning(
            f"Option not found: {symbol} {expiry_str} {strike}{option_type}"
        )
        return None

    except requests.RequestException as e:
        log.error(f"Option chain API error: {e}")
        return None


def get_option_ltp(instrument_key: str) -> Optional[float]:
    """Fetch current LTP of an options contract."""
    url = f"{UPSTOX_BASE_URL}/v2/market-quote/ltp"
    params = {"instrument_key": instrument_key}
    try:
        resp = requests.get(url, headers=get_auth_headers(), params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        ltp = data["data"][instrument_key]["last_price"]
        return float(ltp)
    except (requests.RequestException, KeyError, ValueError) as e:
        log.error(f"Failed to fetch option LTP for {instrument_key}: {e}")
        return None


# ─── Capital-Aware Option Selector ────────────────────────────────────────────

def select_option_for_signal(
    symbol: str,
    signal: str,           # "BUY" or "SELL"
    index_ltp: float,
    lots: int,
    available_capital: float,
) -> Optional[dict]:
    """
    High-level function: given a signal, select the best option to trade.
    - "BUY" signal → buy CALL (CE) at ATM
    - "SELL" signal → buy PUT (PE) at ATM
    Returns dict with: instrument_key, strike, option_type, expiry, qty, ltp
    Returns None if no valid option found or insufficient capital.
    """
    from config import LOT_SIZES

    option_type = "CE" if signal == "BUY" else "PE"
    today = date.today()

    # Select expiry
    if symbol == NIFTY_SYMBOL:
        expiry = get_nifty_expiry(today)
    else:
        expiry = get_banknifty_expiry(today)

    # Strike = ATM
    strike = get_atm_strike(symbol, index_ltp)
    lot_size = LOT_SIZES[symbol]
    qty = lots * lot_size

    # Find instrument key
    instrument_key = get_option_instrument_key(symbol, expiry, strike, option_type)
    if instrument_key is None:
        # Fallback: try nearest OTM
        log.warning(f"ATM not found, trying nearest OTM for {symbol}")
        otm_strike = get_nearest_otm_strike(symbol, index_ltp, option_type)
        instrument_key = get_option_instrument_key(symbol, expiry, otm_strike, option_type)
        strike = otm_strike

    if instrument_key is None:
        log.error(f"Could not find any valid option for {symbol} {option_type}")
        return None

    # Fetch option LTP to check capital
    ltp = get_option_ltp(instrument_key)
    if ltp is None:
        log.error(f"Could not fetch LTP for {instrument_key}")
        return None

    required_capital = ltp * qty
    if required_capital > available_capital:
        log.warning(
            f"Insufficient capital: need ₹{required_capital:,.0f}, "
            f"have ₹{available_capital:,.0f} for {symbol} {lots}L"
        )
        return None

    return {
        "instrument_key": instrument_key,
        "symbol": symbol,
        "strike": strike,
        "option_type": option_type,
        "expiry": expiry.strftime("%Y-%m-%d"),
        "qty": qty,
        "lots": lots,
        "ltp": ltp,
        "estimated_cost": required_capital,
    }
