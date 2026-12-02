from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..deps import get_db
from ..repositories.ideas import ConversationRepository, IdeaRepository, VerdictRepository
from ..schemas import IdeaIn, IdeaOut, TurnIn, VerdictIn, VersionIn, VersionOut
from ..services.ideas import IdeaService, NotFound

router = APIRouter()


def svc(db: Session = Depends(get_db)) -> IdeaService:
    return IdeaService(IdeaRepository(db), VerdictRepository(db), ConversationRepository(db))


def guard(fn):
    """Turn NotFound into HTTP 404."""
    try:
        return fn()
    except NotFound as e:
        raise HTTPException(404, f"not found: {e}") from None


@router.post("/ideas", response_model=IdeaOut, status_code=201)
def create_idea(body: IdeaIn, s: IdeaService = Depends(svc)):
    return s.create(body)


@router.get("/ideas", response_model=list[IdeaOut])
def list_ideas(user_id: str, s: IdeaService = Depends(svc)):
    return s.list_for_user(user_id)


@router.get("/compare")
def compare(user_id: str, ids: str = Query(description="comma separated idea ids"), s: IdeaService = Depends(svc)):
    wanted = [i for i in ids.split(",") if i][:4]
    if len(wanted) < 2:
        raise HTTPException(422, "give at least two idea ids")
    return guard(lambda: s.compare(wanted, user_id))


@router.get("/ideas/{idea_id}", response_model=IdeaOut)
def get_idea(idea_id: str, user_id: str, s: IdeaService = Depends(svc)):
    return guard(lambda: s.get(idea_id, user_id))


@router.get("/ideas/{idea_id}/versions", response_model=list[VersionOut])
def versions(idea_id: str, user_id: str, s: IdeaService = Depends(svc)):
    return guard(lambda: s.versions(idea_id, user_id))


@router.post("/ideas/{idea_id}/versions", response_model=VersionOut, status_code=201)
def add_version(idea_id: str, user_id: str, body: VersionIn, s: IdeaService = Depends(svc)):
    return guard(lambda: s.add_version(idea_id, user_id, body.text, body.change_note))


@router.get("/ideas/{idea_id}/versions/{version}/text")
def version_text(idea_id: str, version: int, user_id: str, s: IdeaService = Depends(svc)):
    return {"text": guard(lambda: s.version_text(idea_id, user_id, version))}


@router.put("/ideas/{idea_id}/versions/{version}/verdict")
def put_verdict(idea_id: str, version: int, user_id: str, body: VerdictIn, s: IdeaService = Depends(svc)):
    guard(lambda: s.save_verdict(idea_id, user_id, version, body.verdict, body.profile_version))
    return {"saved": True}


@router.get("/ideas/{idea_id}/verdict")
def latest_verdict(idea_id: str, user_id: str, version: int | None = None, s: IdeaService = Depends(svc)):
    return guard(lambda: s.get_verdict(idea_id, user_id, version))


@router.post("/ideas/{idea_id}/turns", status_code=201)
def add_turn(idea_id: str, user_id: str, body: TurnIn, s: IdeaService = Depends(svc)):
    return guard(lambda: s.add_turn(idea_id, user_id, body.role, body.text))


@router.get("/ideas/{idea_id}/turns")
def turns(idea_id: str, user_id: str, s: IdeaService = Depends(svc)):
    return guard(lambda: s.turns(idea_id, user_id))
