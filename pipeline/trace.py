"""Trace = everything needed to recompute a bundle without the warehouse; replay(trace) recomputes it."""
from __future__ import annotations

import pandas as pd

from pipeline import api


def _frame_to_json(df: pd.DataFrame) -> dict:
    vals = df.astype(float).to_numpy()
    return {"index": [d.isoformat() for d in df.index], "columns": list(df.columns),
            "data": [[None if v != v else float(v) for v in row] for row in vals]}


def _frame_from_json(d: dict) -> pd.DataFrame:
    df = pd.DataFrame(d["data"], index=pd.DatetimeIndex(pd.to_datetime(d["index"])), columns=d["columns"], dtype=float)
    return df.fillna(float("nan"))


def make_trace(bundle: dict) -> dict:
    """JSON-serialisable trace for a bundle returned by pipeline.api.get_forecast in this process."""
    rec = api._INPUTS.get(bundle.get("trace_id"))
    if rec is None:
        raise KeyError("inputs for this bundle are not cached; call get_forecast again in this process")
    inp = rec["inputs"]
    ev = inp["events"].copy()
    ev["date"] = pd.to_datetime(ev["date"]).dt.date.astype(str)
    return {
        "version": 1,
        "bundle": bundle,
        "vol_kind": bundle["model"],
        "groups": rec["groups"],
        "config": rec["cfg"],
        "inputs": {
            "pair": inp["pair"], "as_of": inp["as_of"], "feats": _frame_to_json(inp["feats"]),
            "feats_hash": rec["details"]["feats_hash"], "events": ev.to_dict("records"),
            "freshness": inp["freshness"], "scores95": inp["scores95"],
        },
        "coefficients": rec["details"]["coefficients"],
        "q": rec["details"]["q"],
    }


def replay(trace: dict) -> dict:
    ti = trace["inputs"]
    events = pd.DataFrame(ti["events"], columns=["date", "event", "event_type", "currency", "source_url"])
    events["date"] = pd.to_datetime(events["date"])
    inputs = {"pair": ti["pair"], "as_of": ti["as_of"], "feats": _frame_from_json(ti["feats"]), "events": events,
              "freshness": ti["freshness"], "scores95": ti["scores95"]}
    bundle, details = api.compute_bundle(inputs, trace["config"], trace["vol_kind"], trace["groups"])
    bundle["trace_id"] = api._trace_id(bundle, details)
    identical = bundle == trace["bundle"] and details["q"] == trace["q"] and details["coefficients"] == trace["coefficients"]
    return {"bundle": bundle, "details": details, "identical": bool(identical),
            "feats_hash_ok": details["feats_hash"] == ti["feats_hash"]}
