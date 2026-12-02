from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Approval, Conversation, DimensionScore, Idea, IdeaVersion, Run, TraceIndex, Verdict


class IdeaRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, idea: Idea, first: IdeaVersion) -> Idea:
        self.db.add(idea)
        self.db.flush()
        self.db.add(first)
        self.db.flush()
        return idea

    def get(self, idea_id: str) -> Idea | None:
        return self.db.get(Idea, idea_id)

    def for_user(self, user_id: str) -> list[Idea]:
        return list(self.db.scalars(select(Idea).where(Idea.user_id == user_id).order_by(Idea.created_at.desc())))

    def versions(self, idea_id: str) -> list[IdeaVersion]:
        return list(
            self.db.scalars(select(IdeaVersion).where(IdeaVersion.idea_id == idea_id).order_by(IdeaVersion.version))
        )

    def version(self, idea_id: str, v: int) -> IdeaVersion | None:
        return self.db.scalar(select(IdeaVersion).where(IdeaVersion.idea_id == idea_id, IdeaVersion.version == v))

    def latest_version_number(self, idea_id: str) -> int:
        return self.db.scalar(select(func.max(IdeaVersion.version)).where(IdeaVersion.idea_id == idea_id)) or 0

    def add_version(self, v: IdeaVersion) -> IdeaVersion:
        self.db.add(v)
        self.db.flush()
        return v


class VerdictRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, idea_id: str, version: int) -> Verdict | None:
        return self.db.scalar(select(Verdict).where(Verdict.idea_id == idea_id, Verdict.version == version))

    def latest(self, idea_id: str) -> Verdict | None:
        return self.db.scalar(
            select(Verdict).where(Verdict.idea_id == idea_id).order_by(Verdict.version.desc()).limit(1)
        )

    def save(self, v: Verdict, scores: list[DimensionScore]) -> Verdict:
        self.db.add(v)
        self.db.flush()
        for s in scores:
            s.verdict_id = v.id
            self.db.add(s)
        self.db.flush()
        return v

    def delete(self, v: Verdict) -> None:
        self.db.delete(v)
        self.db.flush()

    def scores(self, verdict_id: int) -> list[DimensionScore]:
        return list(self.db.scalars(select(DimensionScore).where(DimensionScore.verdict_id == verdict_id)))


class RunRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, run_id: str) -> Run | None:
        return self.db.get(Run, run_id)

    def save(self, r: Run) -> Run:
        self.db.add(r)
        self.db.flush()
        return r


class ApprovalRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, a: Approval) -> Approval:
        self.db.add(a)
        self.db.flush()
        return a

    def get(self, approval_id: int) -> Approval | None:
        return self.db.get(Approval, approval_id)

    def for_run(self, run_id: str) -> list[Approval]:
        return list(self.db.scalars(select(Approval).where(Approval.run_id == run_id).order_by(Approval.id)))


class ConversationRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, c: Conversation) -> Conversation:
        self.db.add(c)
        self.db.flush()
        return c

    def for_idea(self, idea_id: str) -> list[Conversation]:
        return list(
            self.db.scalars(select(Conversation).where(Conversation.idea_id == idea_id).order_by(Conversation.id))
        )


class TraceIndexRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, run_id: str) -> TraceIndex | None:
        return self.db.get(TraceIndex, run_id)

    def save(self, t: TraceIndex) -> TraceIndex:
        self.db.add(t)
        self.db.flush()
        return t
