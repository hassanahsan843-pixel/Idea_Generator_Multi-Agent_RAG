import uuid

from ..models import Conversation, DimensionScore, Idea, IdeaVersion, Verdict
from ..repositories.ideas import ConversationRepository, IdeaRepository, VerdictRepository
from ..schemas import IdeaIn, IdeaOut, VersionOut


class NotFound(Exception):
    pass


def iso(dt) -> str:
    return dt.isoformat() if dt else ""


class IdeaService:
    def __init__(self, ideas: IdeaRepository, verdicts: VerdictRepository, convs: ConversationRepository):
        self.ideas, self.verdicts, self.convs = ideas, verdicts, convs

    def _owned(self, idea_id: str, user_id: str) -> Idea:
        idea = self.ideas.get(idea_id)
        if idea is None or idea.user_id != user_id:  # 404 not 403: do not reveal other users' ideas
            raise NotFound(idea_id)
        return idea

    def create(self, body: IdeaIn) -> IdeaOut:
        idea = Idea(id="idea_" + uuid.uuid4().hex[:10], user_id=body.user_id, title=body.title, source=body.source)
        self.ideas.add(idea, IdeaVersion(idea_id=idea.id, version=1, text=body.text))
        return self._summary(idea)

    def _summary(self, idea: Idea) -> IdeaOut:
        v = self.verdicts.latest(idea.id)
        return IdeaOut(
            id=idea.id,
            user_id=idea.user_id,
            title=idea.title,
            source=idea.source,
            created_at=iso(idea.created_at),
            latest_version=self.ideas.latest_version_number(idea.id),
            latest_verdict=v.verdict if v else None,
            latest_score=v.score if v else None,
            latest_stability=v.stability if v else None,
        )

    def list_for_user(self, user_id: str) -> list[IdeaOut]:
        return [self._summary(i) for i in self.ideas.for_user(user_id)]

    def get(self, idea_id: str, user_id: str) -> IdeaOut:
        return self._summary(self._owned(idea_id, user_id))

    def versions(self, idea_id: str, user_id: str) -> list[VersionOut]:
        self._owned(idea_id, user_id)
        out = []
        for v in self.ideas.versions(idea_id):
            vd = self.verdicts.get(idea_id, v.version)
            out.append(
                VersionOut(
                    idea_id=idea_id,
                    version=v.version,
                    text=v.text,
                    change_note=v.change_note,
                    created_at=iso(v.created_at),
                    verdict=vd.verdict if vd else None,
                    score=vd.score if vd else None,
                )
            )
        return out

    def add_version(self, idea_id: str, user_id: str, text: str, note: str) -> VersionOut:
        self._owned(idea_id, user_id)
        n = self.ideas.latest_version_number(idea_id) + 1
        v = self.ideas.add_version(IdeaVersion(idea_id=idea_id, version=n, text=text, change_note=note))
        return VersionOut(
            idea_id=idea_id, version=n, text=v.text, change_note=v.change_note, created_at=iso(v.created_at)
        )

    def version_text(self, idea_id: str, user_id: str, version: int) -> str:
        self._owned(idea_id, user_id)
        v = self.ideas.version(idea_id, version)
        if v is None:
            raise NotFound(f"{idea_id} v{version}")
        return v.text

    def save_verdict(self, idea_id: str, user_id: str, version: int, payload: dict, profile_version: int) -> Verdict:
        self._owned(idea_id, user_id)
        if self.ideas.version(idea_id, version) is None:
            raise NotFound(f"{idea_id} v{version}")
        old = self.verdicts.get(idea_id, version)
        if old:  # re-running the same version replaces its verdict
            self.verdicts.delete(old)
        v = Verdict(
            idea_id=idea_id,
            version=version,
            run_id=payload.get("run_id", ""),
            verdict=payload["verdict"],
            stability=payload.get("stability", "STABLE"),
            score=payload.get("score", 0),
            confidence=payload.get("confidence", 0),
            payload=payload,
            profile_version=profile_version,
        )
        rows = [
            DimensionScore(
                dimension=s["dimension"],
                score=s["score"],
                confidence=s["confidence"],
                evidence_ids=s.get("evidence_ids", []),
                reason=s.get("reason", ""),
                rubric_version=s.get("rubric_version", ""),
            )
            for s in payload.get("scores", [])
        ]
        return self.verdicts.save(v, rows)

    def get_verdict(self, idea_id: str, user_id: str, version: int | None) -> dict:
        self._owned(idea_id, user_id)
        v = self.verdicts.get(idea_id, version) if version else self.verdicts.latest(idea_id)
        if v is None:
            raise NotFound(f"no verdict for {idea_id}")
        return v.payload

    def compare(self, ids: list[str], user_id: str) -> list[dict]:
        """Latest verdict of each idea with all six dimensions side by side (U9)."""
        rows = []
        for i in ids:
            idea = self._owned(i, user_id)
            v = self.verdicts.latest(i)
            rows.append(
                {
                    "idea_id": i,
                    "title": idea.title,
                    "version": v.version if v else None,
                    "verdict": v.verdict if v else None,
                    "score": v.score if v else None,
                    "stability": v.stability if v else None,
                    "dimensions": {
                        s.dimension: {"score": s.score, "confidence": s.confidence} for s in self.verdicts.scores(v.id)
                    }
                    if v
                    else {},
                }
            )
        return rows

    def add_turn(self, idea_id: str, user_id: str, role: str, text: str) -> dict:
        self._owned(idea_id, user_id)
        c = self.convs.add(Conversation(idea_id=idea_id, role=role, text=text))
        return {"id": c.id, "role": c.role, "text": c.text}

    def turns(self, idea_id: str, user_id: str) -> list[dict]:
        self._owned(idea_id, user_id)
        return [{"id": c.id, "role": c.role, "text": c.text} for c in self.convs.for_idea(idea_id)]
