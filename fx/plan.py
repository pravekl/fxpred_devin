"""Tranche schedule for converting before a deadline."""
from __future__ import annotations

import numpy as np
import pandas as pd


def make_plan(bands: pd.DataFrame, amount: float, deadline, tranches: int = 1,
              event_dates=()) -> tuple[pd.DataFrame, float]:
    if amount is None or amount <= 0:
        raise ValueError("amount must be positive")
    if tranches < 1:
        raise ValueError("tranches must be >= 1")
    if bands.empty:
        raise ValueError("bands are empty")
    deadline = pd.Timestamp(deadline).normalize()
    dates = bands.index.normalize()
    if deadline < dates[0]:
        raise ValueError("deadline is before the first forecast date")

    events = set(pd.DatetimeIndex(pd.to_datetime(list(event_dates))).normalize()) if len(event_dates) else set()
    in_window = dates <= deadline
    candidates = [d for d in dates[in_window] if d not in events]
    if not candidates:
        raise ValueError("no non-event business days before the deadline")

    if tranches == 1:
        chosen = [candidates[0]]
    else:
        pos = np.unique(np.linspace(0, len(candidates) - 1, tranches).round().astype(int))
        chosen = [candidates[i] for i in pos]

    n = len(chosen)
    each = round(amount / n, 2)
    amounts = [each] * n
    amounts[-1] = round(amount - each * (n - 1), 2)
    plan = pd.DataFrame({"amount": amounts}, index=pd.DatetimeIndex(chosen, name="date"))

    at_deadline = bands.loc[in_window].iloc[-1]
    money_at_risk = round(float(amount * (1 - at_deadline["p10"] / at_deadline["p50"])), 2)
    return plan, money_at_risk
