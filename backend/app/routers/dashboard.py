"""Actor-scoped read models. All commands still recheck permissions under lock."""
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import exists, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, property_policy as policy, schemas
from ..core.database import get_db
from ..dependencies import get_current_user
from ..property_lifecycle import EDIT_TARGET
from . import applications as application_api, rentals as rental_api

router = APIRouter()
Property = models.Property
Application = models.RentalApplication
Rental = models.Rental


class ListingView(schemas.VersionedManagedPropertyResponse):
    actions: list[str]
    expired: bool
    restricted: bool


class ApplicationView(schemas.VersionedApplicationResponse):
    decision_reason: str | None
    actions: list[str]


class RentalView(schemas.RentalResponse):
    actions: list[str]
    reviewed: bool


class Dashboard(BaseModel):
    role: models.UserRole
    properties: list[ListingView]
    applications: list[ApplicationView]
    rentals: list[RentalView]


def inventory(db, owner_id):
    history = or_(*(exists().where(model.property_id == Property.id) for model in (
        Application, models.Review, models.Inquiry, models.Message, models.LegacyRentalCase)))
    rows = (db.query(Property, policy.inventory_clear(), history).options(joinedload(Property.images))
            .filter(Property.landlord_id == owner_id, policy.complete_filter())
            .order_by(Property.created_at.desc()))
    for listing, clear, linked in rows:
        actions = []
        if clear and listing.status in EDIT_TARGET:
            actions.append("edit")
            if not linked:
                actions.append("delete")
            if listing.status == "DRAFT":
                actions.append("submit")
            if listing.status in ("PUBLISHED", "EXPIRED"):
                actions.append("renew")
        expired = listing.status == "EXPIRED" or (
            listing.status == "PUBLISHED" and listing.expires_at is not None
            and listing.expires_at <= datetime.utcnow())
        yield ListingView(**policy.managed_view(listing).model_dump(), version=listing.version,
                          actions=actions, expired=expired, restricted=not clear)


def applications(db, actor, tenant, day):
    participant = Application.tenant_id if tenant else Application.landlord_id
    rows = (db.query(Application, models.User.is_verified, models.User.is_blocked)
            .join(models.User, Application.tenant_id == models.User.id)
            .filter(participant == actor.id).order_by(Application.id.desc()).all())
    available = dict(db.query(Property.id, Property.rent).filter(
        policy.public_filter(), Property.id.in_({row.property_id for row, _, _ in rows})))
    pending = {row.property_id for row, _, _ in rows if row.status == "PENDING"}
    for row, verified, blocked in rows:
        actions = []
        pid = row.property_id
        if row.status == "PENDING":
            if tenant:
                actions.append("withdraw")
            else:
                actions.append("reject")
                if pid in available and verified and not blocked and row.move_in_date.date() >= day:
                    rent = Decimal(str(available[pid]))
                    if 0 < rent < 10**12 and rent == rent.quantize(Decimal("0.01")):
                        actions.append("approve")
        elif (tenant and row.status in ("REJECTED", "WITHDRAWN")
              and pid in available and pid not in pending):
            actions.append("reapply")
        # Never expose arbitrary legacy decision text.
        reason = row.decision_reason if row.decision_reason in {
            "APPLICANT_WITHDRAWAL", "LANDLORD_DECISION", "OTHER_APPLICATION_APPROVED",
            "PROPERTY_TERMS_CHANGED"} else None
        yield ApplicationView(**schemas.VersionedApplicationResponse.model_validate(row).model_dump(),
                              decision_reason=reason, actions=actions)


def rentals(db, actor, tenant, participant):
    day = rental_api.utcnow().astimezone(application_api.KARACHI).date()
    rows = db.query(Rental).filter(participant).order_by(Rental.id.desc()).all()
    clear = dict(db.query(Property.id, Property.status).filter(
        Property.id.in_({row.property_id for row in rows}), policy.inventory_clear(check_active=False)))
    reviewed = {rid for rid, in db.query(models.Review.rental_id).filter(
        models.Review.tenant_id == actor.id, models.Review.rental_id.isnot(None))} if tenant else set()
    for row in rows:
        actions = []
        active = clear.get(row.property_id) == "RENTED"
        if active and row.status == "RESERVED":
            actions.append("cancel")
            if day >= row.move_in_date and not (row.tenant_confirmed_at if tenant else row.landlord_confirmed_at):
                actions.append("confirm")
        if active and row.status == "CONFIRMED" and not (
                row.tenant_completed_at if tenant else row.landlord_completed_at):
            actions.append("complete")
        if (tenant and row.id not in reviewed and row.property_id in clear
                and (row.status == "COMPLETED" or (active and row.status == "CONFIRMED"))):
            actions.append("review")
        yield RentalView(**schemas.RentalResponse.model_validate(row).model_dump(),
                         actions=actions, reviewed=row.id in reviewed)


@router.get("/dashboard", response_model=Dashboard)
def dashboard(db: Session = Depends(get_db), actor: models.User = Depends(get_current_user)):
    participant = rental_api.participant_filter(actor)
    tenant = actor.role == models.UserRole.TENANT
    day = application_api.today()
    return Dashboard(role=actor.role, properties=[] if tenant else list(inventory(db, actor.id)),
                     applications=list(applications(db, actor, tenant, day)),
                     rentals=list(rentals(db, actor, tenant, participant)))
