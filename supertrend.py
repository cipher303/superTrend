"""
supertrend.py — SuperTrend indicator matching Pine Script exactly.

Pine Script reference:
  atr         = ta.atr(10)          # RMA-based ATR
  src         = hl2                 # (high + low) / 2
  up          = src - 3.0 * atr    # lower band (support)
  dn          = src + 3.0 * atr    # upper band (resistance)
  buySignal   = trend == 1 and trend[1] == -1
  sellSignal  = trend == -1 and trend[1] == 1
"""

import numpy as np
import pandas as pd
from config import SUPERTREND_ATR_PERIOD, SUPERTREND_MULTIPLIER


def _compute_rma(series: pd.Series, period: int) -> pd.Series:
    """
    Wilder's Moving Average (RMA) — matches Pine Script's ta.atr().

    Formula: rma[i] = (1/period) * value[i] + (1 - 1/period) * rma[i-1]
    Initialized at index (period-1) with the SMA of the first `period` values.
    """
    alpha = 1.0 / period
    result = np.full(len(series), np.nan)
    values = series.values

    # Find first valid index (skip NaNs at the start for True Range)
    first_valid = 0
    while first_valid < len(values) and np.isnan(values[first_valid]):
        first_valid += 1

    init_end = first_valid + period - 1
    if init_end >= len(values):
        return pd.Series(result, index=series.index)

    # Seed with SMA
    result[init_end] = np.nanmean(values[first_valid : first_valid + period])

    # Wilder's smoothing
    for i in range(init_end + 1, len(values)):
        if not np.isnan(values[i]):
            result[i] = alpha * values[i] + (1.0 - alpha) * result[i - 1]

    return pd.Series(result, index=series.index)


def compute_supertrend(
    df: pd.DataFrame,
    atr_period: int = SUPERTREND_ATR_PERIOD,
    multiplier: float = SUPERTREND_MULTIPLIER,
) -> pd.DataFrame:
    """
    Compute SuperTrend on a OHLC dataframe.

    Input columns required: open, high, low, close
    Returns the same dataframe with these additional columns:
        atr          — ATR (RMA-based)
        st_up        — lower band (trend == 1)
        st_dn        — upper band (trend == -1)
        trend        — 1 (bullish) or -1 (bearish)
        buy_signal   — True on the bar where trend flips 1 (long entry)
        sell_signal  — True on the bar where trend flips -1 (short entry)
    """
    df = df.copy()

    # ── True Range ────────────────────────────────────────────────────────────
    prev_close = df["close"].shift(1)
    hl = df["high"] - df["low"]
    hc = (df["high"] - prev_close).abs()
    lc = (df["low"] - prev_close).abs()
    df["tr"] = np.maximum(hl, np.maximum(hc, lc))

    # ── RMA ATR ───────────────────────────────────────────────────────────────
    df["atr"] = _compute_rma(df["tr"], atr_period)

    # ── Source = hl2 ──────────────────────────────────────────────────────────
    df["src"] = (df["high"] + df["low"]) / 2.0

    # ── Band computation (vectorized loop — must be sequential) ───────────────
    n = len(df)
    up_arr  = np.full(n, np.nan)
    dn_arr  = np.full(n, np.nan)
    trend   = np.ones(n, dtype=int)   # start bullish

    closes = df["close"].values
    srcs   = df["src"].values
    atrs   = df["atr"].values

    for i in range(n):
        if np.isnan(atrs[i]):
            continue

        basic_up = srcs[i] - multiplier * atrs[i]
        basic_dn = srcs[i] + multiplier * atrs[i]

        # ── UP band: ratchet upward if price is above ──────────────────────
        if i == 0 or np.isnan(up_arr[i - 1]):
            up_arr[i] = basic_up
        else:
            prev_close_val = closes[i - 1]
            if prev_close_val > up_arr[i - 1]:
                up_arr[i] = max(basic_up, up_arr[i - 1])
            else:
                up_arr[i] = basic_up

        # ── DN band: ratchet downward if price is below ────────────────────
        if i == 0 or np.isnan(dn_arr[i - 1]):
            dn_arr[i] = basic_dn
        else:
            prev_close_val = closes[i - 1]
            if prev_close_val < dn_arr[i - 1]:
                dn_arr[i] = min(basic_dn, dn_arr[i - 1])
            else:
                dn_arr[i] = basic_dn

        # ── Trend determination ────────────────────────────────────────────
        if i == 0:
            trend[i] = 1
        else:
            prev_trend = trend[i - 1]
            prev_dn    = dn_arr[i - 1]
            prev_up    = up_arr[i - 1]

            close_i = closes[i]
            if prev_trend == -1 and close_i > prev_dn:
                trend[i] = 1
            elif prev_trend == 1 and close_i < prev_up:
                trend[i] = -1
            else:
                trend[i] = prev_trend

    df["st_up"]  = up_arr
    df["st_dn"]  = dn_arr
    df["trend"]  = trend

    # ── Signals ───────────────────────────────────────────────────────────────
    prev_trend = df["trend"].shift(1)
    df["buy_signal"]  = (df["trend"] == 1)  & (prev_trend == -1)
    df["sell_signal"] = (df["trend"] == -1) & (prev_trend == 1)

    return df


def get_latest_signal(df: pd.DataFrame) -> dict:
    """
    Return the signal (if any) on the last completed bar.

    Returns dict with keys:
        signal   — "BUY", "SELL", or None
        trend    — current trend (1 or -1)
        close    — last close price
        st_level — relevant SuperTrend line level
    """
    if df.empty or "trend" not in df.columns:
        return {"signal": None, "trend": 0, "close": 0.0, "st_level": 0.0}

    last = df.iloc[-1]
    signal = None
    if last["buy_signal"]:
        signal = "BUY"
    elif last["sell_signal"]:
        signal = "SELL"

    st_level = last["st_up"] if last["trend"] == 1 else last["st_dn"]
    return {
        "signal": signal,
        "trend": int(last["trend"]),
        "close": float(last["close"]),
        "st_level": float(st_level) if not np.isnan(st_level) else 0.0,
    }
