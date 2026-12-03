"""Per-run budgets (Guide 7): caps on tokens, pages, steps and cost. Over budget = stop and ask the user (U4)."""

from dataclasses import dataclass, field

from .config import load_yaml


class OverBudget(Exception):
    def __init__(self, kind: str, spent: float, limit: float):
        super().__init__(f"{kind} budget exceeded: {spent:g} > {limit:g}")
        self.kind, self.spent, self.limit = kind, spent, limit


@dataclass
class RunBudget:
    max_tokens: float = 60000
    max_pages: float = 40
    max_steps: float = 80
    max_cost_usd: float = 0.05
    tokens: float = 0
    pages: float = 0
    steps: float = 0
    cost_usd: float = 0.0
    extended: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_config(cls) -> "RunBudget":
        b = load_yaml("budgets.yaml").get("per_run", {})
        return cls(
            float(b.get("max_tokens", 60000)),
            float(b.get("max_pages", 40)),
            float(b.get("max_steps", 80)),
            float(b.get("max_cost_usd", 0.05)),
        )

    def limit(self, kind: str) -> float:
        return getattr(self, f"max_{kind}") + self.extended.get(kind, 0)

    def spend(self, tokens: float = 0, pages: float = 0, steps: float = 0, cost_usd: float = 0.0) -> None:
        self.tokens += tokens
        self.pages += pages
        self.steps += steps
        self.cost_usd += cost_usd

    def check(self) -> None:
        """Raise OverBudget for the first cap that is exceeded."""
        for kind, spent in (
            ("steps", self.steps),
            ("tokens", self.tokens),
            ("pages", self.pages),
            ("cost_usd", self.cost_usd),
        ):
            if spent > self.limit(kind) + 1e-12:
                raise OverBudget(kind, spent, self.limit(kind))

    def extend(self, kind: str, amount: float) -> None:
        """The user approved going over: raise one cap."""
        self.extended[kind] = self.extended.get(kind, 0) + amount

    def snapshot(self) -> dict[str, dict[str, float]]:
        return {
            k: {"spent": getattr(self, k), "limit": self.limit(k)} for k in ("tokens", "pages", "steps", "cost_usd")
        }
