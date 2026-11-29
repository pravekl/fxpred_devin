"""Wise Platform API quotes (fee + rate for a fixed send amount). Disabled unless WISE_TOKEN is set.

Endpoint (docs.wise.com, API reference "Create an authenticated quote", version 2026Q4):
  POST https://api.wise.com/2026Q4/profiles/{profileId}/quotes  (Bearer token)
Needs WISE_TOKEN and WISE_PROFILE_ID. Override WISE_API_BASE for the sandbox
(https://api.wise-sandbox.com/2026Q4) or another API version.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import pandas as pd
import requests

from connectors._db import connect, last_date, upsert

DEFAULT_BASE = "https://api.wise.com/2026Q4"
PAIRS = [("GBP", "INR"), ("USD", "INR"), ("GBP", "NGN"), ("USD", "NGN")]
SOURCE_AMOUNT = 1000.0
STATUS = None


def _fee(quote: dict, option: dict | None) -> float | None:
    fee = (option or {}).get("fee")
    if isinstance(fee, dict) and fee.get("total") is not None:
        return float(fee["total"])
    # Fallback derived from documented fields: what the source amount buys at the quoted rate vs target.
    src = (option or quote).get("sourceAmount")
    tgt = (option or quote).get("targetAmount")
    rate = quote.get("rate")
    if src is None or tgt is None or not rate:
        return None
    return float(src) - float(tgt) / float(rate)


def parse_quote(quote: dict, pay_in: str = "BANK_TRANSFER", pay_out: str = "BANK_TRANSFER") -> dict:
    opts = [o for o in quote.get("paymentOptions", []) if not o.get("disabled")]
    option = next((o for o in opts if o.get("payIn") == pay_in and o.get("payOut") == pay_out), None)
    return {
        "pair": f"{quote['sourceCurrency']}{quote['targetCurrency']}",
        "source_amount": float(quote.get("sourceAmount") or SOURCE_AMOUNT),
        "fee": _fee(quote, option),
        "rate": float(quote["rate"]),
    }


def fetch(since=None, con=None) -> int | None:
    global STATUS
    token = os.environ.get("WISE_TOKEN")
    if not token:
        STATUS = "disabled (no WISE_TOKEN)"
        return None
    profile = os.environ.get("WISE_PROFILE_ID")
    if not profile:
        STATUS = "disabled (no WISE_PROFILE_ID)"
        return None
    con = con or connect()
    base = os.environ.get("WISE_API_BASE", DEFAULT_BASE).rstrip("/")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    rows = []
    for src, tgt in PAIRS:
        body = {"sourceCurrency": src, "targetCurrency": tgt, "sourceAmount": SOURCE_AMOUNT, "targetAmount": None}
        r = requests.post(f"{base}/profiles/{profile}/quotes", json=body, headers=headers, timeout=30)
        r.raise_for_status()
        rows.append(parse_quote(r.json()))
    df = pd.DataFrame(rows)
    df.insert(0, "date", datetime.now(timezone.utc).date())
    STATUS = "ok"
    return upsert(con, "wise_quotes", df[["date", "pair", "source_amount", "fee", "rate"]], ["date", "pair"])


def last_data_date(con):
    return last_date(con, "wise_quotes")
