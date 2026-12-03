from ..models import Profile
from ..repositories.users import ProfileRepository
from ..schemas import ProfileBody, ProfileOut

FIELDS = ("skills", "hours_per_week", "weeks_available", "team_size", "compute", "goal", "interests")


def to_out(p: Profile) -> ProfileOut:
    return ProfileOut(user_id=p.user_id, version=p.version, **{f: getattr(p, f) for f in FIELDS})


class ProfileService:
    def __init__(self, profiles: ProfileRepository):
        self.profiles = profiles

    def get(self, user_id: str) -> ProfileOut | None:
        p = self.profiles.get(user_id)
        return to_out(p) if p else None

    def update(self, user_id: str, body: ProfileBody) -> ProfileOut | None:
        """Save the profile. The version goes up only when something changed: it is part of every cache key,
        so a changed profile can never be answered from an old verdict (U1)."""
        p = self.profiles.get(user_id)
        if p is None:
            return None
        new = body.model_dump()
        if any(getattr(p, f) != new[f] for f in FIELDS):
            for f in FIELDS:
                setattr(p, f, new[f])
            p.version += 1
            self.profiles.save(p)
        return to_out(p)
