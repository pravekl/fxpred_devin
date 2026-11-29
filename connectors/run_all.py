"""Run every connector independently; one failure never stops the others."""
from __future__ import annotations

import importlib
import re
import sys
import traceback

from connectors._db import connect, record_health

CONNECTORS = [
    "fx_frankfurter", "fx_cbn", "fred", "bis_policy_rates", "gpr",
    "events", "events_upcoming", "gdelt_doc", "context_slow", "wise_quotes",
]


def run_all(con=None, names=CONNECTORS, since=None) -> dict[str, str]:
    con = con or connect()
    results = {}
    for name in names:
        try:
            mod = importlib.import_module(f"connectors.{name}")
        except ModuleNotFoundError:
            continue
        try:
            rows = mod.fetch(since=since, con=con)
            status = getattr(mod, "STATUS", None) or "ok"
            if rows is None:
                rows, status = 0, "disabled"
        except Exception as exc:  # noqa: BLE001 - isolate connector failures
            traceback.print_exc()
            msg = re.sub(r"((?:api_)?key|token)=[^&\s]+", r"\1=***", str(exc), flags=re.I)
            rows, status = 0, f"error: {type(exc).__name__}: {msg}"[:500]
        last = getattr(mod, "last_data_date", lambda c: None)(con)
        record_health(con, name, last, rows, status)
        results[name] = status
        print(f"{name}: {status} ({rows} rows, last {last})")
    return results


if __name__ == "__main__":
    res = run_all()
    sys.exit(0 if any(s == "ok" for s in res.values()) else 1)
