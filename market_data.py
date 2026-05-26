"""
market_data.py — Fetch OHLC candles and index LTP from Upstox.

Expiry support note:
  Upstox historical candle API supports the following minute intervals:
  1, 2, 3, 5, 10, 15, 30, 60, 240 (minutes).

  NIFTY  10m → fetched directly as interval=10
  BANKNIFTY 8m → fetched as interval=1 and resampled to 8T with pandas
"""

import requests
import pandas as pd
from datetime import date, timedelta
from typing import Optional
from auth import get_auth_headers
from config import (
    UPSTOX_BASE_URL,
    NIFTY_INDEX_KEY,
    BANKNIFTY_INDEX_KEY,
    NIFTY_TIMEFRAME,
    BANKNIFTY_TIMEFRAME,
    CANDLE_LOOKBACK,
)
from logger import get_logger

log = get_logger(__name__)


# ─── Index LTP ────────────────────────────────────────────────────────────────

def get_index_ltp(instrument_key: str) -> Optional[float]:
    """
    Fetch the current Last Traded Price for an index.
    Uses /v2/market-quote/ltp endpoint.
    """
    url = f"{UPSTOX_BASE_URL}/v2/market-quote/ltp"
    params = {"instrument_key": instrument_key}
    try:
        resp = requests.get(url, headers=get_auth_headers(), params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        # Response: {"status": "success", "data": {"NSE_INDEX|Nifty 50": {"last_price": 24500.0}}}
        key = instrument_key
        ltp = data["data"][key]["last_price"]
        return float(ltp)
    except (requests.RequestException, KeyError, ValueError) as e:
        log.error(f"Failed to fetch LTP for {instrument_key}: {e}")
        return None


def get_nifty_ltp() -> Optional[float]:
    return get_index_ltp(NIFTY_INDEX_KEY)


def get_banknifty_ltp() -> Optional[float]:
    return get_index_ltp(BANKNIFTY_INDEX_KEY)


# ─── Historical Candle Fetch ───────────────────────────────────────────────────

def _fetch_candles_raw(
    instrument_key: str,
    interval: int,
    from_date: date,
    to_date: date,
) -> Optional[pd.DataFrame]:
    """
    Fetch intraday OHLCV candles from Upstox V3 historical API.

    URL: GET /v3/historical-candle/{instrument_key}/minutes/{interval}/{to_date}/{from_date}
    Returns DataFrame with columns: timestamp, open, high, low, close, volume, oi
    """
    url = (
        f"{UPSTOX_BASE_URL}/v3/historical-candle"
        f"/{requests.utils.quote(instrument_key, safe='')}"
        f"/minutes/{interval}"
        f"/{to_date.strftime('%Y-%m-%d')}"
        f"/{from_date.strftime('%Y-%m-%d')}"
    )
    try:
        resp = requests.get(url, headers=get_auth_headers(), timeout=15)
        resp.raise_for_status()
        data = resp.json()
        candles = data.get("data", {}).get("candles", [])
        if not candles:
            log.warning(f"No candles returned for {instrument_key} ({interval}m) {from_date}→{to_date}")
            return None

        df = pd.DataFrame(
            candles,
            columns=["timestamp", "open", "high", "low", "close", "volume", "oi"],
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df.sort_values("timestamp", inplace=True)
        df.reset_index(drop=True, inplace=True)
        return df

    except requests.RequestException as e:
        log.error(f"HTTP error fetching candles for {instrument_key}: {e}")
        return None
    except (KeyError, ValueError) as e:
        log.error(f"Parse error for candles {instrument_key}: {e}")
        return None


def _resample_to_tf(df: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """
    Resample a 1-minute OHLCV dataframe to a target timeframe using pandas.
    Only includes fully completed bars.
    """
    df = df.copy()
    df.set_index("timestamp", inplace=True)
    rule = f"{minutes}min"
    resampled = df.resample(rule, label="left", closed="left").agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        oi=("oi", "last"),
    )
    resampled.dropna(subset=["open", "close"], inplace=True)
    resampled.reset_index(inplace=True)

    # Drop the last bar — it may be incomplete (still forming)
    if len(resampled) > 1:
        resampled = resampled.iloc[:-1]

    return resampled


def get_nifty_candles() -> Optional[pd.DataFrame]:
    """
    Fetch last CANDLE_LOOKBACK completed 10-minute bars for NIFTY 50.
    Upstox supports 10m natively; we look back ~10 trading days.
    """
    to_date = date.today()
    from_date = to_date - timedelta(days=15)   # ~10 trading days buffer

    # Upstox supports '10' as a direct minute interval
    df = _fetch_candles_raw(NIFTY_INDEX_KEY, 10, from_date, to_date)
    if df is None:
        return None

    # Drop the currently-forming bar (most recent)
    if len(df) > 1:
        df = df.iloc[:-1]

    # Keep only last CANDLE_LOOKBACK bars for performance
    df = df.tail(CANDLE_LOOKBACK).reset_index(drop=True)
    log.debug(f"NIFTY candles fetched: {len(df)} bars (10m)")
    return df


def get_banknifty_candles() -> Optional[pd.DataFrame]:
    """
    Fetch last CANDLE_LOOKBACK completed 8-minute bars for BANKNIFTY.
    Upstox does not have a native 8m interval; fetch 1m and resample.
    Need ~100 bars × 8m = 800 minutes ≈ 3 trading days of 1m data.
    """
    to_date = date.today()
    from_date = to_date - timedelta(days=6)   # ~3 trading days buffer + weekends

    df_1m = _fetch_candles_raw(BANKNIFTY_INDEX_KEY, 1, from_date, to_date)
    if df_1m is None:
        return None

    df = _resample_to_tf(df_1m, 8)
    df = df.tail(CANDLE_LOOKBACK).reset_index(drop=True)
    log.debug(f"BANKNIFTY candles fetched: {len(df)} bars (8m resampled from 1m)")
    return df
