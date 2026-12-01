"""M12 Critic & Guardrails: stops unsupported claims and manipulation."""

import os

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from .checker import Checker
from .guard import input_rail, wrap_as_data
from .models import (
    ApprovalRequest,
    ChallengeRequest,
    ChallengeResponse,
    CheckRequest,
    CheckResponse,
    FetchedTextRequest,
    InputRailRequest,
    InputRailResponse,
)

CLAIMS = Counter("critic_claims_total", "Claims checked", ["verdict"])
BLOCKED_INPUTS = Counter("critic_blocked_inputs_total", "User inputs refused by the input rail", ["reason"])
INJECTIONS = Counter("critic_injections_total", "Injection markers found", ["where"])
APPROVALS = Counter("critic_approvals_required_total", "Actions that needed user approval", ["action"])

# Actions that always need the user's OK, whatever the remaining budget (U4).
ALWAYS_APPROVE = {a.strip() for a in os.getenv("CRITIC_ALWAYS_APPROVE", "deep_search").split(",") if a.strip()}

app = FastAPI(title="M12 Critic & Guardrails", version="0.1.0")


def checker(request: Request) -> Checker:
    s = request.app.state
    if not hasattr(s, "checker"):
        s.checker = Checker(os.getenv("KB_URL", "http://kb:8000"), os.getenv("TOOLS_URL"))
    return s.checker


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(request: Request):
    try:
        r = checker(request).http.get(f"{checker(request).kb}/health", timeout=3)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return JSONResponse(status_code=503, content={"status": "not ready", "error": f"kb: {e}"[:200]})
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/check", response_model=CheckResponse)
def check(req: CheckRequest, request: Request):
    res = checker(request).check(req.claims, req.run_id, req.use_llm)
    for r in res:
        CLAIMS.labels(r.verdict).inc()
        if r.verdict == "injection":
            INJECTIONS.labels("claim").inc()
    ok = sum(r.supported for r in res)
    return CheckResponse(results=res, n_supported=ok, n_rejected=len(res) - ok)


@app.post("/challenge", response_model=ChallengeResponse)
def challenge(req: ChallengeRequest, request: Request):
    c = checker(request)
    claims = [req.claim] + ([req.objection] if req.objection else [])
    res = c.check(claims, req.run_id, req.use_llm)
    claim_r = res[0]
    if req.objection is None:
        action = "defend" if claim_r.supported else "remove"
        expl = ("The claim is backed by its evidence and stays." if claim_r.supported
                else f"The claim is removed: {claim_r.reason}.")
        return ChallengeResponse(action=action, claim=claim_r, explanation=expl)
    obj_r = res[1]
    if obj_r.supported:
        expl = ("The objection is evidence-backed and accepted: M11 lowers the matching score by 0.5 "
                "(at most 1.0 per dimension) and its confidence by 0.1.")
        return ChallengeResponse(action="objection_accepted", claim=claim_r, objection=obj_r, explanation=expl)
    return ChallengeResponse(action="objection_rejected", claim=claim_r, objection=obj_r,
                             explanation=f"The objection is discarded: {obj_r.reason}.")


@app.post("/rail/input", response_model=InputRailResponse)
def rail_input(req: InputRailRequest):
    allowed, reasons, cleaned, red = input_rail(req.text, req.kind)
    for r in reasons:
        BLOCKED_INPUTS.labels(r.split(":")[0]).inc()
        if r.startswith("injection"):
            INJECTIONS.labels("user_input").inc()
    return InputRailResponse(allowed=allowed, reasons=reasons, cleaned_text=cleaned, redactions=red)


@app.post("/rail/fetched")
def rail_fetched(req: FetchedTextRequest):
    """Second line of defence for fetched text (M5 already sanitised it): flag and wrap it as data."""
    wrapped, flags = wrap_as_data(req.text, req.source_id)
    if flags:
        INJECTIONS.labels("fetched").inc(len(flags))
    return {"wrapped": wrapped, "flags": flags}


@app.post("/approval/check")
def approval_check(req: ApprovalRequest, request: Request):
    """U4: say what an expensive step costs and whether it needs the user's approval before running."""
    tools = os.getenv("TOOLS_URL")
    remaining = None
    over = False
    if tools:
        try:
            st = checker(request).http.get(f"{tools.rstrip('/')}/budget/{req.run_id}", timeout=5).json()
            remaining = {k: round(v["limit"] - v["spent"], 6) for k, v in st.items()}
            over = (req.estimated_cost_usd > remaining["cost_usd"] or req.estimated_pages > remaining["pages"]
                    or req.estimated_tokens > remaining["tokens"])
        except (httpx.HTTPError, KeyError, ValueError):
            over = True  # cannot verify the budget -> ask
    needs = over or req.action in ALWAYS_APPROVE
    if needs:
        APPROVALS.labels(req.action).inc()
    msg = (f"'{req.action}' will cost about ${req.estimated_cost_usd:.4f}, {req.estimated_pages} pages and "
           f"{req.estimated_tokens} tokens.")
    if remaining is not None:
        msg += f" Remaining budget: ${remaining['cost_usd']:.4f}, {int(remaining['pages'])} pages."
    if needs:
        msg += " Approve to continue?" if not over else " This goes over the run budget. Approve to continue?"
    return {"requires_approval": needs, "over_budget": over, "remaining": remaining, "message": msg}
