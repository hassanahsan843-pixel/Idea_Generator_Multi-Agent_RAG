import uuid

import bcrypt
from sqlalchemy.exc import IntegrityError

from ..models import Profile, User
from ..repositories.users import ProfileRepository, UserRepository


class EmailTaken(Exception):
    pass


class BadCredentials(Exception):
    pass


class AuthService:
    def __init__(self, users: UserRepository, profiles: ProfileRepository):
        self.users, self.profiles = users, profiles

    def register(self, email: str, password: str) -> User:
        email = email.strip().lower()
        if self.users.by_email(email):
            raise EmailTaken(email)
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        try:
            user = self.users.add(User(id="u_" + uuid.uuid4().hex[:12], email=email, hash=hashed))
        except IntegrityError as e:  # two sign-ups raced
            raise EmailTaken(email) from e
        self.profiles.save(Profile(user_id=user.id))  # every user starts with a default profile (version 1)
        return user

    def verify(self, email: str, password: str) -> User:
        user = self.users.by_email(email.strip().lower())
        # Same error for unknown email and wrong password: do not reveal which accounts exist.
        if not user or not bcrypt.checkpw(password.encode(), user.hash.encode()):
            raise BadCredentials()
        return user
