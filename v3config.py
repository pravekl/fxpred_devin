"""Load the v3 YAML configs."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def load() -> dict:
    return {
        "model": yaml.safe_load((ROOT / "config" / "model.yaml").read_text()),
        "features": yaml.safe_load((ROOT / "config" / "features.yaml").read_text()),
    }


def config_hash(cfg: dict | None = None) -> str:
    cfg = cfg or load()
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:12]
