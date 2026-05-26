"""
notifier.py — Telegram trade notifications.

Setup:
  1. Message @BotFather on Telegram → /newbot → copy the token
  2. Start a chat with your bot and send /start
  3. Message @userinfobot to get your chat ID
  4. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env
"""

import requests
from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DRY_RUN
from logger import get_logger

log = get_logger(__name__)

_TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def _send(message: str) -> bool:
    """Internal: send a message to Telegram. Returns True on success."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log.debug("Telegram not configured — skipping notification.")
        return False

    url = _TELEGRAM_API.format(token=TELEGRAM_BOT_TOKEN)
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_notification": False,
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code != 200:
            log.warning(f"Telegram send failed: {resp.status_code} — {resp.text}")
            return False
        return True
    except requests.RequestException as e:
        log.warning(f"Telegram network error: {e}")
        return False


# ─── Public Notification Helpers ──────────────────────────────────────────────

def notify_signal(symbol: str, signal: str, trend_prev: int, trend_now: int, timeframe: int, close: float) -> None:
    """Alert when SuperTrend flips direction."""
    emoji = "🟢" if signal == "BUY" else "🔴"
    mode_tag = "🔸 DRY RUN" if DRY_RUN else "🔴 LIVE"
    msg = (
        f"{emoji} <b>SIGNAL: {signal}</b> [{mode_tag}]\n"
        f"Symbol : <b>{symbol}</b>\n"
        f"Candle : {timeframe}m\n"
        f"Trend  : {trend_prev} → {trend_now}\n"
        f"Close  : ₹{close:,.2f}"
    )
    log.info(f"📢 Signal notify → {symbol} {signal}")
    _send(msg)


def notify_order_placed(symbol: str, option_type: str, strike: int, expiry: str,
                        qty: int, order_type: str, order_id: str, dry_run: bool) -> None:
    """Alert when an order is placed (or simulated in dry-run)."""
    emoji = "📋" if dry_run else "✅"
    tag = "DRY RUN" if dry_run else "LIVE ORDER"
    msg = (
        f"{emoji} <b>ORDER {tag}</b>\n"
        f"Symbol   : <b>{symbol} {strike} {option_type}</b>\n"
        f"Expiry   : {expiry}\n"
        f"Qty      : {qty} units\n"
        f"Type     : {order_type} NRML\n"
        f"Order ID : <code>{order_id}</code>"
    )
    log.info(f"📋 Order notify → {symbol} {strike}{option_type} qty={qty}")
    _send(msg)


def notify_position_closed(symbol: str, option_type: str, strike: int,
                            entry_price: float, exit_price: float, qty: int, pnl: float) -> None:
    """Alert when an existing position is closed."""
    pnl_emoji = "💰" if pnl >= 0 else "🔻"
    msg = (
        f"{pnl_emoji} <b>POSITION CLOSED</b>\n"
        f"Symbol : <b>{symbol} {strike} {option_type}</b>\n"
        f"Entry  : ₹{entry_price:.2f}  →  Exit: ₹{exit_price:.2f}\n"
        f"Qty    : {qty} units\n"
        f"P&L    : <b>₹{pnl:,.2f}</b>"
    )
    log.info(f"{pnl_emoji} Close notify → {symbol} {strike}{option_type} P&L=₹{pnl:.2f}")
    _send(msg)


def notify_startup(dry_run: bool, capital: float) -> None:
    """Alert on bot startup."""
    mode = "🔸 DRY RUN MODE" if dry_run else "🔴 LIVE TRADING"
    msg = (
        f"🚀 <b>SuperTrend Bot Started</b>\n"
        f"Mode    : {mode}\n"
        f"Capital : ₹{capital:,.0f}\n"
        f"Instruments: NIFTY (10m) + BANKNIFTY (8m)\n"
        f"Orders  : NRML (carry overnight)"
    )
    log.info("Bot started — sending startup notification.")
    _send(msg)


def notify_error(context: str, error: str) -> None:
    """Alert on critical errors."""
    msg = (
        f"⚠️ <b>BOT ERROR</b>\n"
        f"Context : {context}\n"
        f"Error   : <code>{error}</code>"
    )
    log.error(f"Error notify → {context}: {error}")
    _send(msg)


def notify_market_close() -> None:
    """End of day summary notification."""
    msg = "🔔 Market closed (15:30 IST). Bot paused until tomorrow 09:15."
    log.info("Market close notification sent.")
    _send(msg)
