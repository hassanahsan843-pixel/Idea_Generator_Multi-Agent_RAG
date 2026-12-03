from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..deps import get_db
from ..models import Approval, Run, TraceIndex
from ..repositories.ideas import ApprovalRepository, RunRepository, TraceIndexRepository
from ..schemas import ApprovalDecision, ApprovalIn, ApprovalOut, RunIn, RunOut, RunPatch, TraceIndexIn

router = APIRouter()


def run_out(r: Run) -> RunOut:
    return RunOut(id=r.id, user_id=r.user_id, kind=r.kind, status=r.status, idea_id=r.idea_id)


def approval_out(a: Approval) -> ApprovalOut:
    return ApprovalOut(
        id=a.id, run_id=a.run_id, action=a.action, estimated_cost_usd=a.estimated_cost_usd, decision=a.decision
    )


@router.post("/runs", response_model=RunOut, status_code=201)
def create_run(body: RunIn, db: Session = Depends(get_db)):
    repo = RunRepository(db)
    if repo.get(body.id):
        raise HTTPException(409, "run exists")
    return run_out(repo.save(Run(id=body.id, user_id=body.user_id, kind=body.kind, idea_id=body.idea_id)))


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, db: Session = Depends(get_db)):
    r = RunRepository(db).get(run_id)
    if r is None:
        raise HTTPException(404, "no such run")
    return run_out(r)


@router.patch("/runs/{run_id}", response_model=RunOut)
def patch_run(run_id: str, body: RunPatch, db: Session = Depends(get_db)):
    repo = RunRepository(db)
    r = repo.get(run_id)
    if r is None:
        raise HTTPException(404, "no such run")
    if body.status:
        r.status = body.status
    if body.idea_id:
        r.idea_id = body.idea_id
    return run_out(repo.save(r))


@router.post("/approvals", response_model=ApprovalOut, status_code=201)
def ask_approval(body: ApprovalIn, db: Session = Depends(get_db)):
    return approval_out(
        ApprovalRepository(db).add(
            Approval(run_id=body.run_id, action=body.action, estimated_cost_usd=body.estimated_cost_usd)
        )
    )


@router.get("/approvals", response_model=list[ApprovalOut])
def approvals(run_id: str, db: Session = Depends(get_db)):
    return [approval_out(a) for a in ApprovalRepository(db).for_run(run_id)]


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalOut)
def decide(approval_id: int, body: ApprovalDecision, db: Session = Depends(get_db)):
    repo = ApprovalRepository(db)
    a = repo.get(approval_id)
    if a is None:
        raise HTTPException(404, "no such approval")
    if a.decision != "pending":
        raise HTTPException(409, f"already {a.decision}")
    a.decision, a.decided_at = body.decision, datetime.now(UTC)
    return approval_out(repo.add(a))


@router.put("/traces-index")
def upsert_trace_index(body: TraceIndexIn, db: Session = Depends(get_db)):
    repo = TraceIndexRepository(db)
    t = repo.get(body.run_id) or TraceIndex(run_id=body.run_id)
    t.cost_usd, t.latency_ms, t.status, t.steps = body.cost_usd, body.latency_ms, body.status, body.steps
    repo.save(t)
    return {"saved": True}


@router.get("/traces-index/{run_id}")
def get_trace_index(run_id: str, db: Session = Depends(get_db)):
    t = TraceIndexRepository(db).get(run_id)
    if t is None:
        raise HTTPException(404, "no such run")
    return {
        "run_id": t.run_id,
        "cost_usd": t.cost_usd,
        "latency_ms": t.latency_ms,
        "status": t.status,
        "steps": t.steps,
    }
