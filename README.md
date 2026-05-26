# SuperTrend Options Bot 🚀

Automated options trading bot for **NIFTY** and **BANKNIFTY** using the SuperTrend strategy and Upstox API.

| Feature | Details |
|---------|---------|
| Strategy | SuperTrend (ATR=10, Mult=3.0, RMA) |
| NIFTY timeframe | 10-minute candles |
| BANKNIFTY timeframe | 8-minute candles |
| Order type | **NRML** (carry overnight) |
| NIFTY expiry | Weekly **Tuesday** |
| BANKNIFTY expiry | Monthly last **Tuesday** |
| Capital | ₹60,000 |
| Max lots | 2 (NIFTY) or 1+1 (last 13 days of month) |

---

## Quick Start

### 1. Install dependencies
```bash
cd SuperTrendStrategy
pip install -r requirements.txt
```

### 2. Configure credentials
```bash
cp .env.example .env
# Edit .env — fill in your Upstox API key, secret, access token, and Telegram bot token
```

### 3. Get your Upstox Access Token (daily morning step)
1. Go to: `https://api.upstox.com/v2/login/authorization/dialog?response_type=code&client_id=YOUR_KEY&redirect_uri=YOUR_URI`
2. Login → approve → copy `code` from redirect URL
3. Exchange code for token (see [Upstox docs](https://upstox.com/developer/api-documentation/))
4. Paste the `access_token` in your `.env`

### 4. Run in dry-run mode (recommended first)
```bash
DRY_RUN=true python main.py
```

### 5. Test a single strategy cycle
```bash
python main.py --test-signal NIFTY
python main.py --test-signal BANKNIFTY
```

### 6. Check current positions
```bash
python main.py --status
```

### 7. Go live
```bash
# Set DRY_RUN=false in .env, then:
python main.py
```

---

## How It Works

```
Every 10m (NIFTY) / 8m (BANKNIFTY)
     │
     ▼
Fetch OHLC candles from Upstox
     │
     ▼
Compute SuperTrend (ATR=10, Mult=3.0, Wilder's RMA)
     │
     ▼
Signal detected?
   ├── BUY  → Close PUT (if open) → Buy ATM CALL (NRML)
   ├── SELL → Close CALL (if open) → Buy ATM PUT (NRML)
   └── None → Hold existing position
     │
     ▼
Telegram notification + JSONL trade log
```

---

## Capital Allocation

| Period | NIFTY | BANKNIFTY |
|--------|-------|-----------|
| Day 1–17 of month | 2 lots (max) | Not traded |
| Last 13 days of month | 1 lot | 1 lot |

> Lot sizes: NIFTY = 65 units, BANKNIFTY = 30 units (as of Jan 2026)

---

## Expiry Logic

| Instrument | Normal | On Expiry Day |
|-----------|--------|---------------|
| NIFTY | Nearest upcoming Tuesday | Skip to next Tuesday |
| BANKNIFTY | Last Tuesday of current month | Skip to next month's last Tuesday |

---

## File Structure

```
SuperTrendStrategy/
├── main.py             ← Entry point + CLI
├── config.py           ← All constants (loaded from .env)
├── auth.py             ← Token validation
├── market_data.py      ← Upstox OHLC candle fetcher
├── supertrend.py       ← SuperTrend indicator (matches Pine Script)
├── options_selector.py ← Expiry/strike selection + option chain lookup
├── position_manager.py ← Open/close position tracking (positions.json)
├── order_manager.py    ← NRML order placement via Upstox v3
├── strategy.py         ← Signal → decision → order orchestration
├── scheduler.py        ← 30s polling loop, fires at candle closes
├── notifier.py         ← Telegram alerts
├── logger.py           ← Console + JSONL trade journal
├── requirements.txt
├── .env.example        ← Template — copy to .env
├── positions.json      ← Auto-generated: crash-resilient position store
└── trade_log.jsonl     ← Auto-generated: append-only trade history
```

---

## Telegram Setup

1. Message **@BotFather** on Telegram → `/newbot` → follow prompts → copy token
2. Start a chat with your new bot and send `/start`
3. Message **@userinfobot** to get your chat ID
4. Set in `.env`:
   ```
   TELEGRAM_BOT_TOKEN=123456789:ABCxxx
   TELEGRAM_CHAT_ID=987654321
   ```

---

## GCP Deployment (when ready)

```bash
# On a GCP e2-micro VM (always free tier):
sudo apt update && sudo apt install python3-pip python3-venv -y
git clone <your-repo> && cd SuperTrendStrategy
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in credentials

# Run with nohup to keep alive after SSH disconnect
nohup python main.py > bot.log 2>&1 &

# Or use systemd for proper process management
```

---

## Risk Disclaimer

⚠️ This bot places real orders using your money. Always:
- Test thoroughly in `DRY_RUN=true` mode first
- Monitor positions daily
- Ensure your Upstox account has F&O trading enabled
- Past performance (49% win rate, 2.079 PF on NIFTY) does not guarantee future results
