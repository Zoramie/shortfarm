from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"


def load_config(path: str | os.PathLike | None = None) -> dict:
    path = Path(path or os.environ.get("SHORTFARM_CONFIG", ROOT / "config" / "channel.yaml"))
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(name: str, required: bool = True) -> str | None:
    val = os.environ.get(name)
    if required and not val:
        raise RuntimeError(f"Variable d'environnement manquante : {name}")
    return val
