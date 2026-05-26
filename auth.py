"""
auth.py — Upstox access token management.

Upstox tokens expire every 24 hours and require a browser-based OAuth flow.
Strategy:
  1. Read token from UPSTOX_ACCESS_TOKEN in .env
  2. Validate it with a lightweight API call
  3. Warn loudly if invalid and prompt for manual paste
"""

import sys
import requests
from config import UPSTOX_BASE_URL, UPSTOX_ACCESS_TOKEN
from logger import get_logger

log = get_logger(__name__)

# Shared mutable token (can be refreshed at runtime)
_current_token: str = UPSTOX_ACCESS_TOKEN


def get_access_token() -> str:
    """Return the currently active access token."""
    return _current_token


def set_access_token(token: str) -> None:
    """Override the access token at runtime (e.g. after manual refresh)."""
    global _current_token
    _current_token = token
    log.info("Access token updated in memory.")


def validate_token() -> bool:
    """
    Validate the current access token by calling the profile endpoint.
    Returns True if valid, False otherwise.
    """
    token = get_access_token()
    if not token or token == "your_access_token_here":
        log.error("UPSTOX_ACCESS_TOKEN is not set in .env!")
        return False

    url = f"{UPSTOX_BASE_URL}/v2/user/profile"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            name = data.get("data", {}).get("user_name", "Unknown")
            log.info(f"✅ Token valid — logged in as: {name}")
            return True
        elif resp.status_code == 401:
            log.error("❌ Token is EXPIRED or INVALID (HTTP 401). Please refresh.")
            return False
        else:
            log.warning(f"Unexpected status {resp.status_code} during token validation.")
            return False
    except requests.RequestException as e:
        log.error(f"Network error during token validation: {e}")
        return False


def require_valid_token() -> None:
    """
    Called at startup. If token is invalid, prompt the user to paste a new one
    or exit. This is the daily morning ritual.
    """
    if validate_token():
        return

    print("\n" + "="*60)
    print("  ⚠️  UPSTOX ACCESS TOKEN INVALID OR EXPIRED")
    print("="*60)
    print("\nSteps to get a fresh token:")
    print("  1. Go to: https://api.upstox.com/v2/login/authorization/dialog")
    print("     ?response_type=code")
    print(f"     &client_id=<YOUR_API_KEY>")
    print("     &redirect_uri=<YOUR_REDIRECT_URI>")
    print("  2. Login, approve, copy the 'code' from the redirect URL.")
    print("  3. Exchange the code for an access token (see Upstox docs).")
    print("  4. Paste the new access_token below OR update .env and restart.\n")

    try:
        new_token = input("Paste new access_token (or press Enter to exit): ").strip()
    except (KeyboardInterrupt, EOFError):
        new_token = ""

    if not new_token:
        log.error("No token provided. Exiting.")
        sys.exit(1)

    set_access_token(new_token)

    if not validate_token():
        log.error("Pasted token is also invalid. Exiting.")
        sys.exit(1)

    print("\n✅ Token accepted. Update your .env file to persist it.\n")


def get_auth_headers() -> dict:
    """Return authorization headers for all Upstox REST calls."""
    return {
        "Authorization": f"Bearer {get_access_token()}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
