"""
get_token.py — Automated Upstox access token refresh.

Usage (run every morning before market open):
    source venv/bin/activate
    python get_token.py

What it does:
  1. Starts a temporary local web server on port 8765 to catch the OAuth redirect
  2. Opens the Upstox login URL in your browser
  3. You log in once → Upstox redirects to localhost:8765/?code=xxxx
  4. The server catches the code, exchanges it for an access token
  5. Writes UPSTOX_ACCESS_TOKEN=<token> into your .env file automatically
  6. Validates the token and sends a Telegram confirmation

Requirements: python-dotenv, requests (already in requirements.txt)
"""

import os
import sys
import time
import webbrowser
import threading
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from dotenv import load_dotenv, set_key

# ─── Load config from .env ────────────────────────────────────────────────────
load_dotenv()

API_KEY    = os.getenv("UPSTOX_API_KEY", "")
API_SECRET = os.getenv("UPSTOX_API_SECRET", "")
BASE_URL   = "https://api.upstox.com"

# The redirect URI you registered in Upstox developer portal
# Must match EXACTLY. Register http://localhost:8765 in your Upstox app settings.
REDIRECT_URI = "http://localhost:8765"
PORT         = 8765
ENV_FILE     = os.path.join(os.path.dirname(__file__), ".env")

# Shared state between HTTP handler and main thread
_auth_code: str | None = None
_server_done = threading.Event()


# ─── OAuth Callback Handler ───────────────────────────────────────────────────

class _OAuthHandler(BaseHTTPRequestHandler):
    """Tiny HTTP handler to catch Upstox's redirect with ?code=xxx."""

    def do_GET(self):
        global _auth_code
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if "code" in params:
            _auth_code = params["code"][0]
            body = b"""
            <html><body style="font-family:sans-serif;text-align:center;padding:60px">
            <h2 style="color:#2ecc71">&#10003; Authorization successful!</h2>
            <p>You can close this tab and return to the terminal.</p>
            </body></html>
            """
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
        elif "error" in params:
            error = params.get("error", ["unknown"])[0]
            body = f"""
            <html><body style="font-family:sans-serif;text-align:center;padding:60px">
            <h2 style="color:#e74c3c">&#10007; Authorization failed</h2>
            <p>Error: {error}</p>
            </body></html>
            """.encode()
            self.send_response(400)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()
            return

        _server_done.set()

    def log_message(self, format, *args):
        pass  # Suppress default HTTP logs


# ─── Token Exchange ───────────────────────────────────────────────────────────

def _exchange_code_for_token(code: str) -> str:
    """POST to Upstox token endpoint; return access_token string."""
    import requests

    url = f"{BASE_URL}/v2/login/authorization/token"
    payload = {
        "code":          code,
        "client_id":     API_KEY,
        "client_secret": API_SECRET,
        "redirect_uri":  REDIRECT_URI,
        "grant_type":    "authorization_code",
    }
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept":        "application/json",
    }
    resp = requests.post(url, data=payload, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    if "access_token" not in data:
        raise ValueError(f"No access_token in response: {data}")

    return data["access_token"]


def _validate_token(token: str) -> str | None:
    """Validate token and return user_name, or None if invalid."""
    import requests
    try:
        resp = requests.get(
            f"{BASE_URL}/v2/user/profile",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json().get("data", {}).get("user_name", "Unknown")
    except Exception:
        pass
    return None


def _write_token_to_env(token: str) -> None:
    """Update UPSTOX_ACCESS_TOKEN in .env without touching other values."""
    set_key(ENV_FILE, "UPSTOX_ACCESS_TOKEN", token)
    print(f"  ✅ .env updated — UPSTOX_ACCESS_TOKEN written.")


def _send_telegram_notification(token: str, user_name: str) -> None:
    """Optional: send a Telegram message confirming token refresh."""
    import requests
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id   = os.getenv("TELEGRAM_CHAT_ID", "")
    if not bot_token or not chat_id:
        return
    try:
        msg = (
            f"🔑 *Upstox token refreshed*\n"
            f"User: {user_name}\n"
            f"Token: `...{token[-8:]}`\n"
            f"Bot is ready to trade ✅"
        )
        requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": msg, "parse_mode": "Markdown"},
            timeout=10,
        )
    except Exception:
        pass


# ─── Main Flow ────────────────────────────────────────────────────────────────

def main():
    if not API_KEY or not API_SECRET:
        print("❌  UPSTOX_API_KEY or UPSTOX_API_SECRET not set in .env!")
        sys.exit(1)

    print("=" * 60)
    print("  🔑  Upstox Token Refresher")
    print("=" * 60)
    print()

    # ── Step 1: Start local OAuth callback server ─────────────────────────────
    server = HTTPServer(("localhost", PORT), _OAuthHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    print(f"  ⚡ Local callback server started on http://localhost:{PORT}")

    # ── Step 2: Open browser to Upstox login ─────────────────────────────────
    auth_url = (
        f"{BASE_URL}/v2/login/authorization/dialog"
        f"?response_type=code"
        f"&client_id={API_KEY}"
        f"&redirect_uri={urllib.parse.quote(REDIRECT_URI, safe='')}"
    )
    print(f"  🌐 Opening browser for Upstox login...")
    print(f"  URL: {auth_url}\n")
    time.sleep(0.5)
    webbrowser.open(auth_url)

    # ── Step 3: Wait for the callback (timeout: 120 seconds) ─────────────────
    print("  ⏳ Waiting for you to log in... (timeout: 120s)")
    got_code = _server_done.wait(timeout=120)
    server.shutdown()

    if not got_code or not _auth_code:
        print("\n❌  Timed out waiting for authorization. Please try again.")
        sys.exit(1)

    print(f"\n  ✅ Authorization code received.")

    # ── Step 4: Exchange code for token ──────────────────────────────────────
    print("  🔄 Exchanging code for access token...")
    try:
        token = _exchange_code_for_token(_auth_code)
    except Exception as e:
        print(f"\n❌  Token exchange failed: {e}")
        sys.exit(1)

    print(f"  ✅ Access token received: ...{token[-12:]}")

    # ── Step 5: Validate token ────────────────────────────────────────────────
    print("  🔍 Validating token with Upstox profile API...")
    user_name = _validate_token(token)
    if not user_name:
        print("❌  Token validation failed. The token may be invalid.")
        sys.exit(1)

    print(f"  ✅ Logged in as: {user_name}")

    # ── Step 6: Write to .env ─────────────────────────────────────────────────
    _write_token_to_env(token)

    # ── Step 7: Telegram confirmation ─────────────────────────────────────────
    _send_telegram_notification(token, user_name)

    print()
    print("=" * 60)
    print(f"  🚀  All done! Run: python main.py")
    print("=" * 60)


if __name__ == "__main__":
    main()
