from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..deps import get_db
from ..repositories.users import ProfileRepository, UserRepository
from ..schemas import Credentials, ProfileBody, ProfileOut, UserOut
from ..services.auth import AuthService, BadCredentials, EmailTaken
from ..services.profiles import ProfileService

router = APIRouter()


@router.post("/users", response_model=UserOut, status_code=201)
def register(body: Credentials, db: Session = Depends(get_db)):
    try:
        u = AuthService(UserRepository(db), ProfileRepository(db)).register(body.email, body.password)
    except EmailTaken:
        raise HTTPException(409, "email already registered") from None
    return UserOut(id=u.id, email=u.email)


@router.post("/users/verify", response_model=UserOut)
def verify(body: Credentials, db: Session = Depends(get_db)):
    try:
        u = AuthService(UserRepository(db), ProfileRepository(db)).verify(body.email, body.password)
    except BadCredentials:
        raise HTTPException(401, "wrong email or password") from None
    return UserOut(id=u.id, email=u.email)


@router.get("/profiles/{user_id}", response_model=ProfileOut)
def get_profile(user_id: str, db: Session = Depends(get_db)):
    p = ProfileService(ProfileRepository(db)).get(user_id)
    if p is None:
        raise HTTPException(404, "no such user")
    return p


@router.put("/profiles/{user_id}", response_model=ProfileOut)
def put_profile(user_id: str, body: ProfileBody, db: Session = Depends(get_db)):
    p = ProfileService(ProfileRepository(db)).update(user_id, body)
    if p is None:
        raise HTTPException(404, "no such user")
    return p
