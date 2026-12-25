from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from sqlalchemy.orm import Session

from . import models
from .core.config import settings
from .core.database import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")


optional_bearer = OAuth2PasswordBearer(tokenUrl="api/auth/login", auto_error=False)


def optional_viewer_id(token: str | None = Depends(optional_bearer), db: Session = Depends(get_db)):
    """Public reviews remain readable anonymously, including with a stale token."""
    if token:
        try:
            return authenticate(token, db).id
        except HTTPException:
            pass
    return None


def account_by_email(db: Session, email: str, *, lock=False):
    """Read the current role, block flag and session version together."""
    query = db.query(models.User, models.SessionVersion.version).outerjoin(
        models.SessionVersion, models.SessionVersion.user_id == models.User.id
    ).filter(models.User.email == email)
    if lock:
        # Serialize chat writes against an administrator changing this account.
        query = query.with_for_update(read=True, of=models.User)
    return query.one_or_none()


def revoke_sessions(db: Session, user_id: int):
    """Caller holds the user row lock and commits the account change together."""
    version = db.get(models.SessionVersion, user_id)
    if version is None:
        db.add(models.SessionVersion(user_id=user_id, version=1))
    else:
        version.version += 1


def require_active(user: models.User):
    if user.is_blocked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "ACCOUNT_BLOCKED")
    if not user.is_verified:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "NOT_VERIFIED")


def authenticate(token: str, db: Session, *, lock=False) -> models.User:
    invalid = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise invalid from None
    email = payload.get("sub")
    if not isinstance(email, str) or not email:
        raise invalid
    account = account_by_email(db, email, lock=lock)
    if not account:
        raise invalid
    user, version = account
    require_active(user)
    # Tokens issued before versioning remain valid until the first block.
    if payload.get("session_version", 0) != (version or 0):
        raise invalid
    return user


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    return authenticate(token, db)
