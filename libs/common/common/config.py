"""Load weights, thresholds and budgets from config/*.yaml (a ConfigMap on Kubernetes)."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .schemas import DIMENSIONS


def config_dir() -> Path:
    """CONFIG_DIR wins (the ConfigMap mount); otherwise walk up to the repo's config/ folder."""
    env = os.getenv("CONFIG_DIR")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "thresholds.yaml").exists():
            return parent / "config"
    return Path("/etc/idea-validator")


def load_yaml(name: str, directory: Path | None = None) -> dict[str, Any]:
    path = (directory or config_dir()) / name
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a mapping")
    return data


@dataclass(frozen=True)
class EngineConfig:
    """Everything M11 needs. Immutable so the same input always gives the same output."""

    weights: dict[str, dict[str, float]]
    weights_version: str
    t_go: float
    t_no: float
    floor: float
    min_confidence: float
    min_sources: int
    min_platforms: int
    duplicate_override: float
    penalty_per_objection: float
    max_penalty: float
    confidence_penalty: float
    weight_delta_pct: float
    score_delta: float
    thresholds_version: str

    def thresholds(self) -> dict[str, float]:
        return {"T_go": self.t_go, "T_no": self.t_no, "floor": self.floor}


def load_engine_config(directory: Path | None = None) -> EngineConfig:
    w = load_yaml("weights.yaml", directory)
    t = load_yaml("thresholds.yaml", directory)
    weights = {k: {d: float(v[d]) for d in DIMENSIONS} for k, v in w.items() if isinstance(v, dict)}
    for goal, row in weights.items():
        total = sum(row.values())
        if abs(total - 100) > 1e-9:
            raise ValueError(f"weights for {goal} add to {total}, must be 100")
    return EngineConfig(
        weights=weights,
        weights_version=str(w.get("version", "w?")),
        t_go=float(t["T_go"]),
        t_no=float(t["T_no"]),
        floor=float(t["floor"]),
        min_confidence=float(t.get("min_confidence", 0.5)),
        min_sources=int(t.get("evidence_gate", {}).get("min_sources", 3)),
        min_platforms=int(t.get("evidence_gate", {}).get("min_platforms", 2)),
        duplicate_override=float(t.get("duplicate_gate", {}).get("min_differentiation_override", 3)),
        penalty_per_objection=float(t.get("challenge", {}).get("penalty_per_objection", 0.5)),
        max_penalty=float(t.get("challenge", {}).get("max_penalty", 1.0)),
        confidence_penalty=float(t.get("challenge", {}).get("confidence_penalty", 0.1)),
        weight_delta_pct=float(t.get("sensitivity", {}).get("weight_delta_pct", 20)),
        score_delta=float(t.get("sensitivity", {}).get("score_delta", 1.0)),
        thresholds_version=str(t.get("version", "t?")),
    )
