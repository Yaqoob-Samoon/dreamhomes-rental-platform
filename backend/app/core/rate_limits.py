"""Rolling authentication limits. Keep the lock until the route commits or rolls back."""
import hmac
from datetime import timedelta
from math import ceil

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import settings
from .database import SessionLocal
from ..models import AuthAttempt


def database_now(db):
    # Transaction start time can precede a long wait for another worker.
    return db.scalar(select(func.clock_timestamp()))


class AttemptWindow:
    def __init__(self, db: Session, workflow: str, email: str, limit: int,
                 seconds: int, cooldown: int = 0):
        self.db = db
        subject = f"auth-limit:{workflow}:{email.strip().casefold()}"
        digest = hmac.digest(settings.SECRET_KEY.encode(), subject.encode(), "sha256")
        self.bucket = digest.hex()

        # Serialize even the first attempt, when there is no row to lock.
        # Under READ COMMITTED the following SELECT sees the previous commit.
        lock_id = int.from_bytes(digest[:8], "big", signed=True)
        db.execute(select(func.pg_advisory_xact_lock(lock_id)))
        self.now = database_now(db)
        self.retention = timedelta(seconds=max(seconds, cooldown))
        window = timedelta(seconds=seconds)
        recent = db.scalars(
            select(AuthAttempt.occurred_at)
            .where(AuthAttempt.bucket == self.bucket,
                   AuthAttempt.occurred_at > self.now - self.retention)
            .order_by(AuthAttempt.occurred_at.desc()).limit(limit)
        ).all()
        allowed_at = self.now
        if len(recent) == limit:
            allowed_at = max(allowed_at, recent[-1] + window)
        if recent and cooldown:
            allowed_at = max(allowed_at, recent[0] + timedelta(seconds=cooldown))
        self.retry_after = ceil((allowed_at - self.now).total_seconds())
        # After a successful resend, the next constraint may be the hourly cap.
        self.next_wait = cooldown
        if len(recent) + 1 >= limit:
            oldest = self.now if limit == 1 else recent[limit - 2]
            self.next_wait = max(cooldown, ceil((oldest + window - self.now).total_seconds()))

    def enforce(self):
        if self.retry_after:
            raise HTTPException(429, "Too many attempts. Please try again later.",
                                headers={"Retry-After": str(self.retry_after)})

    def record(self):
        self.db.add(AuthAttempt(bucket=self.bucket, occurred_at=self.now,
                                expires_at=self.now + self.retention))

    def reject(self, error: HTTPException):
        # HTTP errors normally roll back the request. Persist the failure first.
        self.record()
        self.db.commit()
        raise error

    def clear(self):
        self.db.execute(delete(AuthAttempt).where(AuthAttempt.bucket == self.bucket))


def purge_expired_attempts():
    # Enforcement does not depend on the scheduler running.
    with SessionLocal.begin() as db:
        db.execute(delete(AuthAttempt).where(AuthAttempt.expires_at <= database_now(db)))
