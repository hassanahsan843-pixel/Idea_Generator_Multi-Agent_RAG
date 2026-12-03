"""M3: the Validate and Discover workflows as state machines (Desc Fig. 2 and 3).

Each step is a function `async (ctx) -> next_state`. `advance` runs steps until the run is finished or waiting
for the user (NEEDS_ANSWER, WAITING_APPROVAL). The whole run is saved after every step, so /answer and /approve simply
change the state and call `advance` again. The verdict always comes from M11, never from this code.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from common import DIMENSIONS, Profile
from common.budget import OverBudget, RunBudget
from common.llm import BudgetExceeded
from common.trace import Tracer

from .backends import BackendError, Backends
from .store import RunStore

TERMINAL = {"DONE", "FAILED"}
WAITING = {"NEEDS_ANSWER", "WAITING_APPROVAL"}
GATE_KEYS = ("n_sources", "n_platforms", "est_hours", "risk_blockers", "duplicate_product", "missing_evidence")
ORDER = {"GO": 0, "PIVOT": 1, "NO-GO": 2, "INSUFFICIENT_EVIDENCE": 3}


@dataclass
class Ctx:
    run: dict[str, Any]
    be: Backends
    store: RunStore
    tracer: Tracer
    budget: RunBudget

    async def call(self, name: str, method: str, path: str, **kw):
        out = await self.be.call(name, method, path, tracer=self.tracer, budget=self.budget, **kw)
        if name in ("validators", "ideation"):
            await self.sync_spend()  # their model calls are metered by M5 per run id
        return out

    async def sync_spend(self) -> None:
        """Copy what M5 says this run has spent into the run budget, and stop (ask the user) if a cap is passed."""
        try:
            st = await self.be.call("tools", "GET", f"/budget/{self.run['id']}", record=False)
        except (BackendError, BudgetExceeded):
            return
        try:
            self.budget.tokens = max(self.budget.tokens, st["tokens"]["spent"])
            self.budget.cost_usd = max(self.budget.cost_usd, st["cost_usd"]["spent"])
            self.budget.pages = max(self.budget.pages, st["pages"]["spent"])
        except (KeyError, TypeError):
            return  # M5 gave no usable numbers: its own caps still apply
        self.budget.check()

    def event(self, type_: str, **d: Any) -> None:
        self.store.event(self.run["id"], type_, **d)


def new_run(kind: str, user_id: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": f"run_{uuid.uuid4().hex[:10]}",
        "kind": kind,
        "user_id": user_id,
        "state": "INTAKE",
        "pending": None,
        "result": None,
        "error": None,
        "cache_hit": False,
        "spent": {},
        **fields,
    }


# --------------------------------------------------------------------------- shared helpers
def clarifying_question(profile: dict, idea_text: str) -> dict | None:
    """U5: ask ONLY what changes the result: no hours = no feasibility gate; a one-line idea cannot be scored."""
    if profile["hours_per_week"] <= 0 or profile["weeks_available"] <= 0:
        return {
            "id": "hours",
            "field": "hours_per_week",
            "text": "How many hours per week and how many weeks can you give this? (needed for the feasibility gate)",
        }
    if len(idea_text.split()) < 6:
        return {
            "id": "detail",
            "field": "idea_text",
            "text": "Who is this for and what problem does it solve? (the idea is too short to score)",
        }
    return None


def parse_hours(answer: str) -> tuple[float, float] | None:
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", answer)]
    if len(nums) >= 2:
        return nums[0], nums[1]
    if len(nums) == 1:
        return nums[0], 12.0
    return None


def pause_for_budget(ctx: Ctx, e: BudgetExceeded | OverBudget, action: str, retry_state: str) -> str:
    """U4: say what it costs and wait. On approve the run raises the cap and continues from `retry_state`."""
    kind, spent, limit = e.kind, e.spent, e.limit
    ctx.run["pending"] = {
        "type": "approval",
        "action": action,
        "kind": kind,
        "spent": spent,
        "limit": limit,
        "retry_state": retry_state,
        "message": f"'{action}' goes over the run budget ({kind}: {spent:g} of {limit:g}). Approve to continue?",
    }
    ctx.event("approval", **ctx.run["pending"])
    ctx.tracer.emit("orchestrator", "decision", tool="approval_requested", output=ctx.run["pending"])
    return "WAITING_APPROVAL"


# --------------------------------------------------------------------------- validate steps
async def v_intake(ctx: Ctx) -> str:
    r = ctx.run
    guard = await ctx.call("critic", "POST", "/rail/input", json={"text": r["idea_text"], "kind": "idea"})
    if not guard["allowed"]:
        ctx.tracer.emit("orchestrator", "decision", tool="injection_blocked", output=guard["reasons"])
        r["error"] = {"code": "input_blocked", "message": "Your text was blocked: " + "; ".join(guard["reasons"])}
        return "FAILED"
    r["idea_text"] = guard["cleaned_text"]
    r["profile"] = await ctx.call("profile", "GET", f"/profiles/{r['user_id']}")
    q = clarifying_question(r["profile"], r["idea_text"])
    if q:
        r["pending"] = {"type": "question", **q}
        ctx.event("question", **r["pending"])
        return "NEEDS_ANSWER"
    if not r.get("idea_id"):
        idea = await ctx.call(
            "profile",
            "POST",
            "/ideas",
            json={
                "user_id": r["user_id"],
                "title": r["idea_text"][:60].strip(),
                "text": r["idea_text"],
                "source": r.get("source", "own"),
            },
        )
        r["idea_id"], r["version"] = idea["id"], 1
    return "CACHE"


async def v_cache(ctx: Ctx) -> str:
    r = ctx.run
    reg = await ctx.call("agentops", "GET", "/registry", record=True)
    r["versions_in_use"] = {
        "rubrics": ",".join(sorted(reg["rubrics"].values())),
        "weights": reg["config"]["weights"],
        "thresholds": reg["config"]["thresholds"],
        "engine": reg["engine"],
    }
    key = await ctx.call(
        "profile",
        "POST",
        "/cache/key",
        json={
            "idea_text": r["idea_text"],
            "profile_version": r["profile"]["version"],
            "rubric_version": r["versions_in_use"]["rubrics"],
            "weights_version": reg["config"]["weights"],
            "thresholds_version": reg["config"]["thresholds"],
            "engine_version": reg["engine"],
        },
    )
    r["cache_key"] = key["key"]
    if not r.get("force"):
        try:
            hit = await ctx.call("profile", "GET", f"/cache/verdict/{r['cache_key']}")
            r["result"] = {**hit["value"], "cache_hit": True, "idea_id": r["idea_id"], "version": r.get("version", 1)}
            r["cache_hit"] = True
            ctx.tracer.emit("orchestrator", "decision", tool="cache_hit", cache_hit=True, output=r["cache_key"][:12])
            return "CARD_FROM_CACHE"
        except BackendError as e:
            if e.status != 404:
                raise
    return "SCORING"


async def v_scoring(ctx: Ctx) -> str:
    r = ctx.run
    body = {"idea": r["idea_text"], "profile": r["profile"], "run_id": r["id"]}
    if r.get("rescore"):  # what-if: re-run only the scorers that own the changed dimensions
        body["dimensions"] = r["rescore"]
    try:
        out = await ctx.call(
            "validators", "POST", "/validate", json=body, agent="validators", timeout_s=ctx.be.timeout_s * 3
        )
    except (BudgetExceeded, OverBudget) as e:
        return pause_for_budget(ctx, e, "score_idea", "SCORING")
    base = {s["dimension"]: s for s in r.get("scores", [])}
    base.update({s["dimension"]: s for s in out["scores"]})
    r["scores"] = [base[d] for d in DIMENSIONS if d in base]
    r["gates"] = {**r.get("gates", {}), **out.get("gate_updates", {})}
    r["evidence"] = {**r.get("evidence", {}), **out["evidence"]}
    r["facts"] = out["facts"]
    return "VERDICT"


async def v_verdict(ctx: Ctx) -> str:
    r = ctx.run
    body = {
        "idea_id": r["idea_id"],
        "version": r.get("version", 1),
        "run_id": r["id"],
        "profile": r["profile"],
        "scores": r["scores"],
        "gates": {
            k: v
            for k, v in r["gates"].items()
            if k in ("n_sources", "n_platforms", "est_hours", "risk_blockers", "duplicate_product", "missing_evidence")
        },
        "objections": r.get("objections", []),
    }
    if len(r["scores"]) != len(DIMENSIONS):
        r["error"] = {"code": "incomplete_scores", "message": "Not all six dimensions were scored."}
        return "FAILED"
    verdict = await ctx.call("verdict", "POST", "/verdict", json=body, agent="verdict_engine")
    verdict["versions"] = {
        **verdict.get("versions", {}),
        **{f"used_{k}": v for k, v in r.get("versions_in_use", {}).items()},
    }
    r["verdict"] = verdict
    ctx.tracer.emit("orchestrator", "decision", tool="verdict_input", input=body, output=verdict)
    return "CARD"


async def v_card(ctx: Ctx) -> str:
    r = ctx.run
    v = r["verdict"]
    card = {
        **v,
        "cache_hit": False,
        "evidence": {i: r["evidence"].get(i) for s in v["scores"] for i in s["evidence_ids"] if i in r["evidence"]},
        "facts": r.get("facts"),
        "inputs": {
            "gates": {k: v for k, v in r["gates"].items() if k in GATE_KEYS},
            "objections": r.get("objections", []),
        },
    }
    r["result"] = card
    await ctx.call(
        "profile",
        "PUT",
        f"/ideas/{r['idea_id']}/versions/{r.get('version', 1)}/verdict",
        params={"user_id": r["user_id"]},
        json={"verdict": card, "profile_version": r["profile"]["version"]},
    )
    if r.get("cache_key") and not r.get("objections"):
        await ctx.call("profile", "PUT", "/cache", json={"key": r["cache_key"], "value": card}, record=False)
    await ctx.call(
        "agentops",
        "POST",
        "/verdicts/record",
        json={
            "run_id": r["id"],
            "verdict": v["verdict"],
            "stability": v["stability"],
            "score": v["score"],
            "goal": r["profile"]["goal"],
        },
        record=False,
    )
    return "DONE"


async def v_card_from_cache(ctx: Ctx) -> str:
    return "DONE"


VALIDATE = {
    "INTAKE": v_intake,
    "CACHE": v_cache,
    "SCORING": v_scoring,
    "VERDICT": v_verdict,
    "CARD": v_card,
    "CARD_FROM_CACHE": v_card_from_cache,
}


# --------------------------------------------------------------------------- discover steps
async def d_intake(ctx: Ctx) -> str:
    r = ctx.run
    wish = r.get("niche_wish") or ""
    if wish:
        guard = await ctx.call("critic", "POST", "/rail/input", json={"text": wish, "kind": "chat"})
        if not guard["allowed"]:
            ctx.tracer.emit("orchestrator", "decision", tool="injection_blocked", output=guard["reasons"])
            r["error"] = {"code": "input_blocked", "message": "Your text was blocked: " + "; ".join(guard["reasons"])}
            return "FAILED"
        r["niche_wish"] = guard["cleaned_text"]
    r["profile"] = await ctx.call("profile", "GET", f"/profiles/{r['user_id']}")
    if r.get("deep") and not r.get("deep_approved"):
        chk = await ctx.call(
            "critic",
            "POST",
            "/approval/check",
            json={
                "run_id": r["id"],
                "action": "deep_search",
                "estimated_cost_usd": 0.02,
                "estimated_pages": 15,
                "estimated_tokens": 4000,
            },
        )
        if chk["requires_approval"]:
            r["pending"] = {
                "type": "approval",
                "action": "deep_search",
                "kind": "deep_search",
                "message": chk["message"],
                "retry_state": "DEEP_SEARCH",
            }
            ctx.event("approval", **r["pending"])
            return "WAITING_APPROVAL"
        return "DEEP_SEARCH"
    return "IDEAS"


async def d_deep_search(ctx: Ctx) -> str:
    r = ctx.run
    r["deep_approved"] = True
    sources = await ctx.call("scouts", "GET", "/sources")
    names = [
        s["name"] if isinstance(s, dict) else s
        for s in (sources.get("sources", sources) if isinstance(sources, dict) else sources)
    ][:2]
    for src in names:
        try:
            await ctx.call(
                "scouts",
                "POST",
                "/scout",
                json={
                    "source": src,
                    "query": r.get("niche_wish") or " ".join(r["profile"]["interests"]) or "idea",
                    "limit": 20,
                    "run_id": r["id"],
                },
                agent="scout",
            )
        except BackendError as e:  # a failed source never fails the run
            ctx.tracer.emit("scout", "decision", tool="source_failed", error=str(e)[:150])
    return "IDEAS"


async def d_ideas(ctx: Ctx) -> str:
    r = ctx.run
    try:
        out = await ctx.call(
            "ideation",
            "POST",
            "/discover",
            json={
                "profile": r["profile"],
                "niche_wish": r.get("niche_wish"),
                "run_id": r["id"],
                "n_ideas": r.get("n_ideas", 3),
                "max_rounds": 3,
            },
            agent="ideation",
            timeout_s=ctx.be.timeout_s * 6,
        )
    except (BudgetExceeded, OverBudget) as e:
        return pause_for_budget(ctx, e, "debate", "IDEAS")
    r["ideas"], r["dropped"], r["rounds"] = out["ideas"], out["dropped"], out["rounds"]
    r["validated"] = []
    return "VALIDATE_EACH"


async def d_validate_each(ctx: Ctx) -> str:
    """Survivors go through the Validate workflow one after the other (so a stored run replays in the same order)."""
    r = ctx.run
    while len(r["validated"]) < len(r["ideas"]):
        idea = r["ideas"][len(r["validated"])]
        try:
            out = await ctx.call(
                "validators",
                "POST",
                "/validate",
                json={"idea": idea["text"], "profile": r["profile"], "run_id": r["id"]},
                agent="validators",
                timeout_s=ctx.be.timeout_s * 3,
            )
        except (BudgetExceeded, OverBudget) as e:
            return pause_for_budget(ctx, e, "validate_ideas", "VALIDATE_EACH")
        if out.get("gates") is None:
            r["validated"].append({"idea": idea, "error": "scores incomplete"})
            continue
        stored = await ctx.call(
            "profile",
            "POST",
            "/ideas",
            json={"user_id": r["user_id"], "title": idea["title"], "text": idea["text"], "source": "generated"},
        )
        body = {
            "idea_id": stored["id"],
            "version": 1,
            "run_id": r["id"],
            "profile": r["profile"],
            "scores": out["scores"],
            "gates": out["gates"],
            "objections": [{"dimension": o["dimension"], "text": o["text"]} for o in idea.get("objections", [])],
        }
        v = await ctx.call("verdict", "POST", "/verdict", json=body, agent="verdict_engine")
        card = {**v, "cache_hit": False, "evidence": out["evidence"]}
        await ctx.call(
            "profile",
            "PUT",
            f"/ideas/{stored['id']}/versions/1/verdict",
            params={"user_id": r["user_id"]},
            json={"verdict": card, "profile_version": r["profile"]["version"]},
        )
        await ctx.call(
            "agentops",
            "POST",
            "/verdicts/record",
            json={
                "run_id": r["id"],
                "verdict": v["verdict"],
                "stability": v["stability"],
                "score": v["score"],
                "goal": r["profile"]["goal"],
            },
            record=False,
        )
        r["validated"].append({"idea": idea, "idea_id": stored["id"], "verdict": card})
        ctx.event("idea_validated", title=idea["title"], verdict=v["verdict"], score=v["score"])
    return "RANK"


async def d_rank(ctx: Ctx) -> str:
    """Ranked list: GO before PIVOT before NO-GO before INSUFFICIENT_EVIDENCE; stable verdicts first; then score."""
    r = ctx.run
    rows = []
    for x in r["validated"]:
        v = x.get("verdict")
        if not v:
            continue
        reason = (v["reasons"] or [""])[0]
        rows.append(
            {
                "idea_id": x["idea_id"],
                "title": x["idea"]["title"],
                "text": x["idea"]["text"],
                "verdict": v["verdict"],
                "stability": v["stability"],
                "score": v["score"],
                "confidence": v["confidence"],
                "reason": reason,
                "gap_evidence_ids": x["idea"]["gap_evidence_ids"],
                "weakest_dimension": v.get("weakest_dimension"),
            }
        )
    rows.sort(key=lambda x: (ORDER[x["verdict"]], x["stability"] != "STABLE", -x["score"]))
    r["result"] = {"ideas": rows, "dropped": r["dropped"], "rounds": r["rounds"]}
    return "DONE"


DISCOVER = {
    "INTAKE": d_intake,
    "DEEP_SEARCH": d_deep_search,
    "IDEAS": d_ideas,
    "VALIDATE_EACH": d_validate_each,
    "RANK": d_rank,
}
GRAPHS = {"validate": VALIDATE, "discover": DISCOVER}


# --------------------------------------------------------------------------- the engine
async def advance(ctx: Ctx) -> dict[str, Any]:
    """Run steps until the run is done, failed, or waiting for the user."""
    r, steps = ctx.run, GRAPHS[ctx.run["kind"]]
    guard = 0
    while r["state"] not in TERMINAL | WAITING:
        guard += 1
        if guard > 30:  # a bug in the transition table must not loop forever
            r["state"], r["error"] = "FAILED", {"code": "loop", "message": "too many transitions"}
            break
        state = r["state"]
        ctx.event("state", state=state)
        try:
            nxt = await steps[state](ctx)
        except (BudgetExceeded, OverBudget) as e:
            nxt = pause_for_budget(ctx, e, state.lower(), state)
        except BackendError as e:
            r["error"] = {"code": "backend_error", "message": f"{e.name} is not answering: {e.detail}"}
            nxt = "FAILED"
        except Exception as e:  # never leave a run hanging in a half state
            r["error"] = {"code": "internal", "message": f"{type(e).__name__}: {str(e)[:200]}"}
            nxt = "FAILED"
        ctx.tracer.emit("orchestrator", "decision", tool="transition", input=state, output=nxt)
        r["state"] = nxt
        r["spent"] = ctx.budget.snapshot()
        ctx.store.save(r)
    if r["state"] in TERMINAL:
        ctx.tracer.emit(
            "orchestrator",
            "decision",
            tool="run_done",
            output={"state": r["state"], "verdict": (r.get("result") or {}).get("verdict")},
        )
        ctx.event("result" if r["state"] == "DONE" else "error", result=r.get("result"), error=r.get("error"))
        await _mark(ctx, "DONE" if r["state"] == "DONE" else "FAILED")
    else:
        await _mark(ctx, r["state"])
    ctx.store.save(r)
    return r


async def _mark(ctx: Ctx, status: str) -> None:
    try:
        await ctx.be.call(
            "profile",
            "PATCH",
            f"/runs/{ctx.run['id']}",
            json={"status": status, "idea_id": ctx.run.get("idea_id")},
            record=False,
        )
    except (BackendError, BudgetExceeded):
        pass  # the run row is bookkeeping: never fail a run over it


def make_profile(d: dict) -> Profile:
    return Profile(**{k: v for k, v in d.items() if k in Profile.model_fields})
