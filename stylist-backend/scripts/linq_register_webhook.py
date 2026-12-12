"""Register this backend's webhook with Linq and store the signing secret in .env.

Usage (from stylist-backend/), after `make tunnel` gives you a public HTTPS URL:
    uv run python scripts/linq_register_webhook.py https://<your-tunnel>.trycloudflare.com

Linq returns the signing secret ONCE (docs: it can't be retrieved later). This script writes
it directly into .env as LINQ_WEBHOOK_SECRET and never prints it.
Docs checked 2026-12-11: POST /v3/webhook-subscriptions {target_url, subscribed_events}.
"""

import os
import re
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
EVENTS = ["message.received", "reaction.added"]


def write_env(name: str, value: str) -> None:
    text = ENV.read_text() if ENV.exists() else ""
    line = f"{name}={value}"
    if re.search(rf"^{name}=.*$", text, flags=re.M):
        text = re.sub(rf"^{name}=.*$", lambda _: line, text, flags=re.M)
    else:
        text += ("" if text.endswith("\n") or not text else "\n") + line + "\n"
    ENV.write_text(text)


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit("Usage: linq_register_webhook.py https://<public-url>  (must be HTTPS)")
    public_url = sys.argv[1].rstrip("/")
    load_dotenv(ENV)
    api_key = os.environ.get("LINQ_API_KEY")
    if not api_key:
        sys.exit("Set LINQ_API_KEY in .env first.")

    target = f"{public_url}/webhooks/linq?version=2026-02-03"
    resp = httpx.post(
        "https://api.linqapp.com/api/partner/v3/webhook-subscriptions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"target_url": target, "subscribed_events": EVENTS},
        timeout=30,
    )
    if resp.status_code >= 300:
        sys.exit(f"Linq returned HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    secret = data.get("signing_secret") or (data.get("data") or {}).get("signing_secret")
    if not secret:
        sys.exit(f"Registered, but no signing_secret in the response. Keys: {sorted(data)}")

    write_env("LINQ_WEBHOOK_SECRET", secret)
    write_env("PUBLIC_BASE_URL", public_url)  # so try-on image URLs are reachable by Linq
    print(f"Webhook registered: {target}")
    print(f"Events: {', '.join(EVENTS)}")
    print("Signing secret saved to .env as LINQ_WEBHOOK_SECRET (not shown).")
    print("PUBLIC_BASE_URL set to the tunnel. Restart `make api` to load both.")


if __name__ == "__main__":
    main()
