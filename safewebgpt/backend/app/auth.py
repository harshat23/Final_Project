"""Module 1 (accounts): password hashing and sign-in tokens."""
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings
from .models import Session, User, now

hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)
_DUMMY = hasher.hash("not a real password")


def verify(password: str, stored: str | None) -> bool:
    try:
        # Hash even for unknown emails, so timing does not reveal who has an account.
        return hasher.verify(stored or _DUMMY, password) and stored is not None
    except VerificationError:
        return False


def make_token(user: User) -> str:
    return jwt.encode({"sub": str(user.id), "exp": now() + timedelta(hours=12)}, settings.secret_key, "HS256")


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    try:
        uid = int(jwt.decode(cred.credentials, settings.secret_key, algorithms=["HS256"])["sub"]) if cred else None
    except jwt.PyJWTError:
        uid = None
    with Session() as db:
        user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user
