from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml


@dataclass(frozen=True)
class DomainRule:
    host: str
    kind: str  # api | web | llm
    rate_per_sec: float
    burst: int
    cache_ttl_s: int = 0
    auth: str | None = None
    rate_per_sec_unauth: float | None = None


class AllowList:
    def __init__(self, rules: dict[str, DomainRule], version: str = "?"):
        self.rules = rules
        self.version = version

    @classmethod
    def load(cls, path: Path) -> "AllowList":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        rules = {
            host.lower(): DomainRule(host=host.lower(), **cfg) for host, cfg in raw["domains"].items()
        }
        return cls(rules, raw.get("version", "?"))

    def rule_for(self, url: str) -> DomainRule | None:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            return None
        if parts.username or parts.password:
            return None
        return self.rules.get(parts.hostname.lower())
