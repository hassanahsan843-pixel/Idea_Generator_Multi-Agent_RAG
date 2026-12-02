"""Load the versioned rubric files (rubrics/<dimension>@v<N>.yaml)."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


def rubrics_dir() -> Path:
    env = os.getenv("RUBRICS_DIR")
    if env:
        return Path(env)
    for parent in Path(__file__).resolve().parents:
        if (parent / "rubrics").is_dir():
            return parent / "rubrics"
    return Path("/etc/idea-validator/rubrics")


@lru_cache(maxsize=64)
def load_rubric(dimension: str, version: int | None = None, directory: str | None = None) -> dict[str, Any]:
    """Latest version of a dimension's rubric unless `version` is given."""
    d = Path(directory) if directory else rubrics_dir()
    if version is None:
        found = sorted(d.glob(f"{dimension}@v*.yaml"), key=lambda p: int(p.stem.split("@v")[1]))
        if not found:
            raise FileNotFoundError(f"no rubric for {dimension} in {d}")
        path = found[-1]
    else:
        path = d / f"{dimension}@v{version}.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["rubric_version"] = f"{doc['dimension']}@v{doc['version']}"
    return doc
