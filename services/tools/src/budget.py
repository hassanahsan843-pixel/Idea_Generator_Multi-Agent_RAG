"""Per-run budgets (pages, tokens, cost) enforced in the tool layer.

Over budget -> BudgetExceeded -> HTTP 402. The orchestrator then asks the user (U4) and, if approved,
calls POST /budget/{run_id}/extend.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

TTL = 7 * 24 * 3600


class BudgetExceeded(Exception):
    def __init__(self, kind: str, spent: float, limit: float):
        super().__init__(f"{kind} budget exceeded: {spent} >= {limit}")
        self.kind, self.spent, self.limit = kind, spent, limit


@dataclass
class Limits:
    max_pages: float
    max_tokens: float
    max_cost_usd: float


def load_limits(path: Path) -> Limits:
    try:
        per_run = yaml.safe_load(path.read_text(encoding="utf-8"))["per_run"]
        return Limits(per_run["max_pages"], per_run["max_tokens"], per_run["max_cost_usd"])
    except FileNotFoundError:
        return Limits(40, 60000, 0.05)


class Budget:
    def __init__(self, store, limits: Limits):
        self.store = store
        self.limits = limits

    async def _limit(self, run_id: str, kind: str, base: float) -> float:
        return base + float(await self.store.get(f"budget:{run_id}:extra:{kind}") or 0)

    async def status(self, run_id: str) -> dict:
        out = {}
        for kind, base in (
            ("pages", self.limits.max_pages),
            ("tokens", self.limits.max_tokens),
            ("cost_usd", self.limits.max_cost_usd),
        ):
            out[kind] = {
                "spent": float(await self.store.get(f"budget:{run_id}:{kind}") or 0),
                "limit": await self._limit(run_id, kind, base),
            }
        return out

    async def check(self, run_id: str | None, kind: str) -> None:
        if not run_id:
            return  # scheduled scouts (CronJob) run without a user budget
        st = (await self.status(run_id))[kind]
        if st["spent"] >= st["limit"]:
            raise BudgetExceeded(kind, st["spent"], st["limit"])

    async def add(self, run_id: str | None, kind: str, amount: float) -> None:
        if run_id and amount:
            await self.store.incrbyfloat(f"budget:{run_id}:{kind}", amount, TTL)

    async def extend(self, run_id: str, kind: str, amount: float) -> None:
        await self.store.incrbyfloat(f"budget:{run_id}:extra:{kind}", amount, TTL)
