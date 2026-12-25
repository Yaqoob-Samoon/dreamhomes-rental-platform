"""PostgreSQL delivery leases. No open transaction during external I/O."""
import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update

from . import models, schemas
from .core.database import SessionLocal
from .core.email import send_email_sync
from .routers.notifications import deliver_notification

Job = models.NotificationDelivery
MAX_ATTEMPTS = 5
LEASE = timedelta(minutes=2)
BATCH_SIZE = 50
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Claim:
    notification_id: int
    channel: str
    attempt: int


def claim_one(notification_ids=None):
    # The attempt counter also fences a previous worker after lease recovery.
    with SessionLocal.begin() as db:
        query = select(Job).where(Job.status.in_(("PENDING", "LEASED")),
                                  Job.available_at <= func.statement_timestamp())
        if notification_ids is not None:
            query = query.where(Job.notification_id.in_(notification_ids))
        job = db.scalar(query.order_by(Job.available_at, Job.notification_id, Job.channel)
                        .limit(1).with_for_update(skip_locked=True))
        if job is None:
            return None
        if job.attempts >= MAX_ATTEMPTS:
            # The worker disappeared on its final attempt.
            job.status = "FAILED"
            return Claim(job.notification_id, job.channel, 0)
        job.status = "LEASED"
        job.attempts += 1
        job.available_at = func.clock_timestamp() + LEASE
        return Claim(job.notification_id, job.channel, job.attempts)


def owns(claim):
    return ((Job.notification_id == claim.notification_id) & (Job.channel == claim.channel)
            & (Job.status == "LEASED") & (Job.attempts == claim.attempt)
            & (Job.available_at > func.clock_timestamp()))


def load_delivery(claim):
    # Resolve the current recipient without storing addresses or copying private payloads.
    with SessionLocal() as db:
        user, notice = models.User, models.Notification
        query = (select(Job.subject, notice, user.email, user.role)
                 .join_from(Job, notice, Job.notification_id == notice.id)
                 .join(user, user.id == notice.user_id)
                 .where(owns(claim), user.id == Job.recipient_id,
                        user.is_blocked.is_(False), user.is_verified.is_(True)))
        result = db.execute(query).one_or_none()
        if result is None:
            return None
        subject, notification, email, role = result
        if claim.channel == "EMAIL":
            if not email or role != models.UserRole.TENANT or notification.type != "APPLICATION_STATUS":
                return None
            return email, subject, notification.message, f"notification-{notification.id}-email"
        return notification.user_id, schemas.NotificationResponse.model_validate(notification).model_dump(mode="json")


def settle(claim, outcome):
    values = {"status": outcome}
    if outcome == "RETRY":
        if claim.attempt >= MAX_ATTEMPTS:
            values["status"] = "FAILED"
        else:
            delay = timedelta(seconds=30 * 2 ** (claim.attempt - 1))
            values.update(status="PENDING", available_at=func.clock_timestamp() + delay)
    with SessionLocal.begin() as db:
        return db.execute(update(Job).where(owns(claim)).values(**values)
                          .execution_options(synchronize_session=False)).rowcount == 1


async def process(claim):
    try:
        args = await asyncio.to_thread(load_delivery, claim)
        if args is None:
            outcome = "SKIPPED"
        else:
            if claim.channel == "EMAIL":
                sent = await asyncio.to_thread(send_email_sync, *args)
            else:
                sent = await asyncio.wait_for(deliver_notification(*args), timeout=15)
            outcome = "SENT" if sent else "RETRY"
    except Exception as exc:
        logger.warning("Notification transport failed (%s)", type(exc).__name__)
        outcome = "RETRY"
    await asyncio.to_thread(settle, claim, outcome)


async def dispatch(notification_ids=None):
    """Bounded poll shared by post-commit wakeups and the periodic worker."""
    try:
        for _ in range(BATCH_SIZE):
            claim = await asyncio.to_thread(claim_one, notification_ids)
            if claim is None:
                break
            if claim.attempt:
                await process(claim)
    except Exception as exc:
        # The transaction has already committed. A later poll can recover the job.
        logger.error("Notification poll failed (%s)", type(exc).__name__)


def commit(db, tasks, notices):
    db.flush()
    ids = [schemas.NotificationResponse.model_validate(n).id for n in notices]
    db.commit()
    if ids:
        tasks.add_task(dispatch, ids[:BATCH_SIZE])
