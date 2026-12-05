"""Load the labelled verdict set and the members' labels."""

import json
import os
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
LABELS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")
MEMBERS = ("hussain", "ahsan")


def data_dir() -> Path:
    return Path(os.getenv("EVAL_DIR") or HERE.parents[1] / "eval/verdict")


def load_set() -> dict:
    return yaml.safe_load((data_dir() / "ideas.yaml").read_text(encoding="utf-8"))


def load_json(name: str, default=None):
    path = data_dir() / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(name: str, value) -> None:
    (data_dir() / name).write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")
