import os
from dataclasses import dataclass, field

from common.config import load_yaml


def _budget(key: str, default: float) -> float:
    try:
        b = load_yaml("budgets.yaml")
        return float(b.get("retries", {}).get(key, default))
    except Exception:
        return default


@dataclass
class Settings:
    kb_url: str = field(default_factory=lambda: os.getenv("KB_URL", "http://kb:8000"))
    tools_url: str = field(default_factory=lambda: os.getenv("TOOLS_URL", "http://tools:8000"))
    critic_url: str = field(default_factory=lambda: os.getenv("CRITIC_URL", "http://critic:8000"))
    scorer_url: str = field(default_factory=lambda: os.getenv("SCORER_URL", ""))  # M10; empty = hosted model only
    agentops_url: str = field(default_factory=lambda: os.getenv("AGENTOPS_URL", ""))
    timeout_s: float = field(default_factory=lambda: _budget("timeout_s", 30))
    max_attempts: int = field(default_factory=lambda: int(_budget("max_attempts", 2)))
    k: int = 8
