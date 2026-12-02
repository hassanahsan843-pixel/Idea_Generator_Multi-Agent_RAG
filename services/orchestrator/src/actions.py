"""Actions on a finished or waiting run: answer a question, approve a step, challenge a claim, apply a what-if."""

from __future__ import annotations

from typing import Any

from common import DIMENSIONS

from .backends import BackendError
from .graph import Ctx, advance, new_run, parse_hours


class ActionError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


async def answer(ctx: Ctx, question_id: str, text: str) -> dict[str, Any]:
    """U5: apply the user's answer and resume. The answer goes through the input rail like any user text."""
    r = ctx.run
    p = r.get("pending")
    if r["state"] != "NEEDS_ANSWER" or not p or p.get("id") != question_id:
        raise ActionError("no_such_question", "This run is not waiting for that answer.")
    guard = await ctx.call("critic", "POST", "/rail/input", json={"text": text, "kind": "answer"})
    if not guard["allowed"]:
        ctx.tracer.emit("orchestrator", "decision", tool="injection_blocked", output=guard["reasons"])
        raise ActionError("input_blocked", "Your answer was blocked: " + "; ".join(guard["reasons"]), 422)
    text = guard["cleaned_text"]
    ctx.tracer.emit("orchestrator", "decision", tool="answer", input=question_id, output=text[:200])
    await ctx.call(
        "profile",
        "POST",
        f"/ideas/{r['idea_id']}/turns",
        params={"user_id": r["user_id"]},
        json={"role": "user", "text": text},
        record=False,
    ) if r.get("idea_id") else None
    if p["field"] == "hours_per_week":
        parsed = parse_hours(text)
        if not parsed:
            raise ActionError(
                "bad_answer", "Please answer with numbers, for example '10 hours a week for 12 weeks'.", 422
            )
        prof = {**r["profile"], "hours_per_week": parsed[0], "weeks_available": parsed[1]}
        await ctx.call(
            "profile",
            "PUT",
            f"/profiles/{r['user_id']}",
            json={
                k: prof[k]
                for k in ("skills", "hours_per_week", "weeks_available", "team_size", "compute", "goal", "interests")
            },
        )
    else:
        r["idea_text"] = (r["idea_text"] + ". " + text).strip()
    r["pending"], r["state"] = None, "INTAKE"
    return await advance(ctx)


async def approve(ctx: Ctx, decision: str) -> dict[str, Any]:
    """U4: the user approves or declines the step the run is waiting on."""
    r = ctx.run
    p = r.get("pending")
    if r["state"] != "WAITING_APPROVAL" or not p:
        raise ActionError("nothing_to_approve", "This run is not waiting for approval.")
    ctx.tracer.emit(
        "orchestrator", "decision", tool=f"approval_{'granted' if decision == 'approved' else 'declined'}", output=p
    )
    await ctx.call("profile", "POST", "/approvals", json={"run_id": r["id"], "action": p["action"]}, record=False)
    r["pending"] = None
    if decision == "approved":
        if p["kind"] in ("tokens", "pages", "steps", "cost_usd"):
            extra = {"tokens": 20000, "pages": 20, "steps": 40, "cost_usd": 0.05}[p["kind"]]
            ctx.budget.extend(p["kind"], extra)
            if p["kind"] != "steps":  # M5 enforces tokens, pages and cost on its side
                m5 = {"tokens": "tokens", "pages": "pages", "cost_usd": "cost_usd"}[p["kind"]]
                await ctx.call("tools", "POST", f"/budget/{r['id']}/extend", json={m5: extra}, record=False)
        if p["kind"] == "deep_search":
            r["deep_approved"] = True
        r["state"] = p["retry_state"]
    elif p["kind"] == "deep_search":
        r["deep"], r["state"] = False, "IDEAS"  # no deep search: use what the knowledge base already has
    else:
        r["state"], r["error"] = (
            "FAILED",
            {"code": "declined", "message": "You declined the extra spend, so the run stopped."},
        )
    return await advance(ctx)


def _claim(card: dict, dimension: str) -> dict:
    s = next((x for x in card["scores"] if x["dimension"] == dimension), None)
    if s is None:
        raise ActionError("unknown_dimension", f"No such dimension: {dimension}", 422)
    return {
        "claim_id": f"{card['idea_id']}_{dimension}",
        "text": s["reason"] or f"{dimension} score {s['score']}",
        "evidence_ids": s["evidence_ids"],
        "dimension": dimension,
    }


async def challenge(ctx: Ctx, card: dict, dimension: str, objection_text: str | None) -> dict[str, Any]:
    """U8: M12 re-checks the claim against its evidence. A removed claim becomes an objection; M11 recomputes."""
    claim = _claim(card, dimension)
    ctx.tracer.emit("orchestrator", "decision", tool="challenge", input={"dimension": dimension})
    body: dict[str, Any] = {"claim": claim, "run_id": ctx.run["id"]}
    if objection_text:
        body["objection"] = {
            "claim_id": claim["claim_id"] + "_obj",
            "text": objection_text,
            "evidence_ids": claim["evidence_ids"],
            "dimension": dimension,
        }
    res = await ctx.call("critic", "POST", "/challenge", json=body, agent="critic")
    if res["action"] in ("defend", "objection_rejected"):
        return {"action": res["action"], "explanation": res["explanation"], "verdict": None}
    objections = [
        *card.get("inputs", {}).get("objections", []),
        {"dimension": dimension, "text": objection_text or res["explanation"]},
    ]
    return {"action": res["action"], "explanation": res["explanation"], "objections": objections}


def whatif_run(
    user_id: str, idea_id: str, base_version: int, card: dict, idea_text: str, dimension: str, change_text: str
) -> dict[str, Any]:
    """U7: a new run (version + 1) that keeps the old scores and re-scores only the scorer that owns `dimension`."""
    if dimension not in DIMENSIONS:
        raise ActionError("unknown_dimension", f"No such dimension: {dimension}", 422)
    run = new_run(
        "validate",
        user_id,
        idea_id=idea_id,
        version=base_version + 1,
        force=True,
        rescore=[dimension],
        objections=[],
        idea_text=f"{idea_text}\n\nChange for version {base_version + 1}: {change_text}",
        scores=card["scores"],
        gates=card.get("inputs", {}).get("gates", {}),
        evidence=card.get("evidence", {}),
    )
    return run


__all__ = ["ActionError", "BackendError", "answer", "approve", "challenge", "whatif_run"]
