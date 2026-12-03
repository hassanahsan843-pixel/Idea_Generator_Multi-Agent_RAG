"""M3 Orchestrator API. Only the gateway (M1) calls it. Runs execute in the background; clients follow by SSE."""

import asyncio
import json
import os
from typing import Any, Literal

import redis as redis_lib
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, Field

from common.budget import RunBudget
from common.config import load_yaml
from common.health import health_router
from common.trace import Tracer

from . import actions
from .backends import BackendError, Backends
from .graph import TERMINAL, Ctx, advance, new_run
from .store import RunStore

RUNS = Counter("orchestrator_runs_total", "Runs started", ["kind"])
OUTCOMES = Counter("orchestrator_run_outcomes_total", "Runs that stopped", ["kind", "state"])


class ValidateIn(BaseModel):
    user_id: str
    idea_text: str = Field(min_length=3, max_length=5000)
    idea_id: str | None = None


class DiscoverIn(BaseModel):
    user_id: str
    niche_wish: str | None = Field(default=None, max_length=300)
    deep: bool = False
    n_ideas: int = Field(default=3, ge=1, le=5)


class AnswerIn(BaseModel):
    question_id: str
    answer: str = Field(min_length=1, max_length=2000)


class ApproveIn(BaseModel):
    decision: Literal["approved", "declined"]


class ChallengeIn(BaseModel):
    user_id: str
    dimension: str
    version: int | None = None
    objection: str | None = Field(default=None, max_length=600)


class WhatIfIn(BaseModel):
    user_id: str
    version: int
    dimension: str
    change: str = Field(min_length=3, max_length=500)
    to_score: float | None = Field(default=None, ge=0, le=5)
    preview: bool = False  # True: only ask M11 what the verdict would be (no re-scoring, no new version)


def default_urls() -> dict[str, str]:
    e = os.getenv
    return {
        "profile": e("PROFILE_URL", "http://profile:8000"),
        "validators": e("VALIDATORS_URL", "http://validators:8000"),
        "verdict": e("VERDICT_URL", "http://verdict:8000"),
        "critic": e("CRITIC_URL", "http://critic:8000"),
        "ideation": e("IDEATION_URL", "http://ideation:8000"),
        "agentops": e("AGENTOPS_URL", "http://agentops:8000"),
        "tools": e("TOOLS_URL", "http://tools:8000"),
        "scouts": e("SCOUTS_URL", "http://scouts:8000"),
    }


def create_app(redis_client=None, backends: Backends | None = None) -> FastAPI:
    app = FastAPI(title="M3 Orchestrator", version="1.0.0")
    cfg = load_yaml("budgets.yaml")
    retries = cfg.get("retries", {})
    app.state.store = RunStore(
        redis_client or redis_lib.Redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379/0"), decode_responses=True)
    )
    app.state.be = backends or Backends(
        default_urls(), timeout_s=float(retries.get("timeout_s", 30)), attempts=int(retries.get("max_attempts", 2))
    )
    app.state.tasks = {}
    app.state.locks = {}
    app.include_router(health_router({"redis": lambda: app.state.store.r.ping()}))

    def ctx_for(run: dict[str, Any]) -> Ctx:
        tracer = Tracer(run["id"], app.state.be.urls.get("agentops"), listener=None)
        b = RunBudget.from_config()
        b.__dict__.update(run.get("budget_state", {}))
        ctx = Ctx(run, app.state.be, app.state.store, tracer, b)
        return ctx

    async def drive(run_id: str, fn, *args) -> None:
        """Run one action under the run's lock, save the budget with the run, and count the outcome."""
        lock = app.state.locks.setdefault(run_id, asyncio.Lock())
        async with lock:
            run = app.state.store.load(run_id)
            ctx = ctx_for(run)
            try:
                out = await fn(ctx, *args) if args or fn is not advance else await advance(ctx)
            except actions.ActionError:
                raise
            out["budget_state"] = {
                k: getattr(ctx.budget, k) for k in ("tokens", "pages", "steps", "cost_usd", "extended")
            }
            app.state.store.save(out)
            if out["state"] in TERMINAL:
                OUTCOMES.labels(out["kind"], out["state"]).inc()

    def start(run: dict[str, Any]) -> str:
        app.state.store.save(run)
        keep = (
            "idea_text",
            "idea_id",
            "niche_wish",
            "deep",
            "n_ideas",
            "version",
            "force",
            "rescore",
            "objections",
            "scores",
            "gates",
            "evidence",
        )
        Tracer(run["id"], app.state.be.urls.get("agentops")).emit(
            "orchestrator",
            "decision",
            tool="run_request",
            input={"kind": run["kind"], "user_id": run["user_id"], "fields": {k: run[k] for k in keep if k in run}},
        )
        RUNS.labels(run["kind"]).inc()
        task = asyncio.get_running_loop().create_task(_safe(run["id"]))
        app.state.tasks[run["id"]] = task
        return run["id"]

    async def _safe(run_id: str, fn=advance, *args) -> None:
        try:
            await drive(run_id, fn, *args)
        except Exception as e:  # last resort: the run must end in a visible state
            run = app.state.store.load(run_id)
            run.update(state="FAILED", error={"code": "internal", "message": f"{type(e).__name__}: {str(e)[:200]}"})
            app.state.store.save(run)
            app.state.store.event(run_id, "error", error=run["error"])

    async def register(run: dict[str, Any]) -> None:
        await app.state.be.call(
            "profile",
            "POST",
            "/runs",
            json={"id": run["id"], "user_id": run["user_id"], "kind": run["kind"], "idea_id": run.get("idea_id")},
            record=False,
        )

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    def need_run(run_id: str) -> dict[str, Any]:
        run = app.state.store.load(run_id)
        if run is None:
            raise HTTPException(404, "no such run")
        return run

    def public(run: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "id",
            "kind",
            "user_id",
            "state",
            "pending",
            "result",
            "error",
            "cache_hit",
            "spent",
            "idea_id",
            "version",
        )
        return {k: run.get(k) for k in keys}

    @app.post("/validate", status_code=202)
    async def validate(body: ValidateIn):
        run = new_run("validate", body.user_id, idea_text=body.idea_text, idea_id=body.idea_id)
        await register(run)
        return {"run_id": start(run)}

    @app.post("/discover", status_code=202)
    async def discover(body: DiscoverIn):
        run = new_run("discover", body.user_id, niche_wish=body.niche_wish, deep=body.deep, n_ideas=body.n_ideas)
        await register(run)
        return {"run_id": start(run)}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str):
        return public(need_run(run_id))

    @app.post("/runs/{run_id}/answer", status_code=202)
    async def answer(run_id: str, body: AnswerIn):
        need_run(run_id)
        try:  # validate the answer before returning so a bad answer is a clear 4xx
            await asyncio.wait_for(drive(run_id, actions.answer, body.question_id, body.answer), 60)
        except actions.ActionError as e:
            raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
        return public(need_run(run_id))

    @app.post("/runs/{run_id}/approve", status_code=202)
    async def approve(run_id: str, body: ApproveIn):
        run = need_run(run_id)
        if run["state"] != "WAITING_APPROVAL":  # check first, then start: the task changes the state at once
            raise HTTPException(409, {"code": "nothing_to_approve", "message": "This run is not waiting for approval."})
        app.state.tasks[run_id] = asyncio.get_running_loop().create_task(_safe(run_id, actions.approve, body.decision))
        return {"accepted": True}

    @app.get("/runs/{run_id}/events")
    async def events(run_id: str, request: Request, after: int = 0):
        """Server-sent events: state changes, questions, approvals, results, and the agents' trace records from M13."""
        need_run(run_id)

        async def gen():
            n, seq = after, 0
            while True:
                for ev in app.state.store.events(run_id, n):
                    n += 1
                    yield f"id: {n}\nevent: {ev['type']}\ndata: {json.dumps(ev, default=str)}\n\n"
                try:
                    t = await app.state.be.call(
                        "agentops", "GET", f"/runs/{run_id}/trace", params={"after": seq}, record=False
                    )
                    for rec in t["records"]:
                        seq = max(seq, rec.get("seq", 0))
                        slim = {
                            k: rec.get(k)
                            for k in (
                                "seq",
                                "agent",
                                "kind",
                                "tool",
                                "tokens_in",
                                "tokens_out",
                                "cost_usd",
                                "latency_ms",
                                "cache_hit",
                                "error",
                                "ts",
                            )
                        }
                        yield f"event: trace\ndata: {json.dumps({'type': 'trace', **slim})}\n\n"
                except (BackendError, Exception):
                    pass  # the live panel degrades to state events only
                run = app.state.store.load(run_id)
                if (run and run["state"] in TERMINAL) and not app.state.store.events(run_id, n):
                    yield "event: end\ndata: {}\n\n"
                    return
                if await request.is_disconnected():
                    return
                await asyncio.sleep(0.4)

        return StreamingResponse(
            gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )

    async def load_card(idea_id: str, user_id: str, version: int | None) -> tuple[dict, dict]:
        be = app.state.be
        try:
            card = await be.call(
                "profile",
                "GET",
                f"/ideas/{idea_id}/verdict",
                params={"user_id": user_id, **({"version": version} if version else {})},
                record=False,
            )
            idea = await be.call("profile", "GET", f"/ideas/{idea_id}", params={"user_id": user_id}, record=False)
        except BackendError as e:
            raise HTTPException(404 if e.status == 404 else 502, f"{e}") from None
        return card, idea

    @app.post("/ideas/{idea_id}/challenge")
    async def challenge(idea_id: str, body: ChallengeIn):
        card, idea = await load_card(idea_id, body.user_id, body.version)
        run = new_run("validate", body.user_id, idea_id=idea_id, version=card["version"])
        await register(run)
        ctx = ctx_for(run)
        try:
            res = await actions.challenge(ctx, card, body.dimension, body.objection)
        except actions.ActionError as e:
            raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
        if res["action"] in ("defend", "objection_rejected"):
            return res
        new_version = (
            await app.state.be.call(
                "profile",
                "POST",
                f"/ideas/{idea_id}/versions",
                params={"user_id": body.user_id},
                json={
                    "text": await _text(idea_id, body.user_id, card["version"]),
                    "change_note": f"Challenge accepted on {body.dimension}",
                },
            )
        )["version"]
        profile = await app.state.be.call("profile", "GET", f"/profiles/{body.user_id}", record=False)
        req = {
            "idea_id": idea_id,
            "version": new_version,
            "run_id": run["id"],
            "profile": profile,
            "scores": card["scores"],
            "gates": card["inputs"]["gates"],
            "objections": res["objections"],
        }
        verdict = await app.state.be.call(
            "verdict", "POST", "/verdict", json=req, tracer=ctx.tracer, agent="verdict_engine"
        )
        out = {
            **verdict,
            "cache_hit": False,
            "evidence": card.get("evidence", {}),
            "inputs": {"gates": card["inputs"]["gates"], "objections": res["objections"]},
        }
        await app.state.be.call(
            "profile",
            "PUT",
            f"/ideas/{idea_id}/versions/{new_version}/verdict",
            params={"user_id": body.user_id},
            json={"verdict": out, "profile_version": profile["version"]},
            record=False,
        )
        ctx.tracer.emit(
            "orchestrator", "decision", tool="run_done", output={"state": "DONE", "verdict": verdict["verdict"]}
        )
        return {"action": res["action"], "explanation": res["explanation"], "verdict": out, "title": idea["title"]}

    async def _text(idea_id: str, user_id: str, version: int) -> str:
        return (
            await app.state.be.call(
                "profile", "GET", f"/ideas/{idea_id}/versions/{version}/text", params={"user_id": user_id}, record=False
            )
        )["text"]

    @app.post("/ideas/{idea_id}/whatif")
    async def whatif(idea_id: str, body: WhatIfIn):
        card, _ = await load_card(idea_id, body.user_id, body.version)
        profile = await app.state.be.call("profile", "GET", f"/profiles/{body.user_id}", record=False)
        if body.preview:  # instant answer from M11: same inputs, one score overridden
            if body.to_score is None:
                raise HTTPException(422, "to_score is required for a preview")
            base = {
                "idea_id": idea_id,
                "version": body.version,
                "run_id": "preview",
                "profile": profile,
                "scores": card["scores"],
                "gates": card["inputs"]["gates"],
                "objections": card["inputs"]["objections"],
            }
            v = await app.state.be.call(
                "verdict", "POST", "/whatif", json={"base": base, "overrides": {body.dimension: body.to_score}}
            )
            return {"preview": True, "verdict": v}
        text = await _text(idea_id, body.user_id, body.version)
        try:
            run = actions.whatif_run(body.user_id, idea_id, body.version, card, text, body.dimension, body.change)
        except actions.ActionError as e:
            raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
        await app.state.be.call(
            "profile",
            "POST",
            f"/ideas/{idea_id}/versions",
            params={"user_id": body.user_id},
            json={"text": run["idea_text"], "change_note": body.change},
            record=False,
        )
        await register(run)
        return {"run_id": start(run), "version": run["version"]}

    return app


def build() -> FastAPI:
    return create_app()
