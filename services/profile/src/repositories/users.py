from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Profile, User


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email))

    def get(self, user_id: str) -> User | None:
        return self.db.get(User, user_id)

    def add(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user


class ProfileRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, user_id: str) -> Profile | None:
        return self.db.get(Profile, user_id)

    def save(self, p: Profile) -> Profile:
        self.db.add(p)
        self.db.flush()
        return p
