"""Dev only: write signed Telegram initData to miniapp/.env.local.

This lets `npm run dev` open the Mini App in a normal browser and still pass the
backend's initData check (NFR-08). The token is used here to sign, and never reaches the
frontend: only the signed data does. It expires after 24 h; run the script again then.

    python backend/scripts/dev_init_data.py [--telegram-id 1001] [--name Dara]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.auth import sign_init_data  # noqa: E402
from app.config import REPO_ROOT, get_settings  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--telegram-id", type=int, default=1001)
    parser.add_argument("--name", default="Dev Student")
    args = parser.parse_args()

    token = get_settings().telegram_bot_token
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set (put it in .env)")
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "dev",
        # Telegram also sends an Ed25519 "signature"; the SDK requires the field to exist.
        "signature": "dev-signature",
        "user": json.dumps({"id": args.telegram_id, "first_name": args.name}, separators=(",", ":")),
    }
    out = REPO_ROOT / "miniapp" / ".env.local"
    out.write_text(f"VITE_DEV_INIT_DATA={sign_init_data(fields, token)}\n", encoding="utf-8")
    print(f"Wrote {out} (valid for 24 h)")


if __name__ == "__main__":
    main()
