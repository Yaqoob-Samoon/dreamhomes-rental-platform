from pathlib import Path

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Enum, Float,
    ForeignKey, ForeignKeyConstraint, Identity, Index, Integer, Numeric, String,
    UniqueConstraint, event, func, text,
)
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from .core.database import Base

class UserRole(str, enum.Enum):
    TENANT = "TENANT"
    LANDLORD = "LANDLORD"
    ADMIN = "ADMIN"

class ApplicationStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class RentalStatus(str, enum.Enum):
    RESERVED = "RESERVED"
    CONFIRMED = "CONFIRMED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class PropertyStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PENDING_REVIEW = "PENDING_REVIEW"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    SUSPENDED = "SUSPENDED"
    EXPIRED = "EXPIRED"
    RENTED = "RENTED"
    ARCHIVED = "ARCHIVED"

# app/models.py (Baqi models waise hi rahenge, sirf User class mein yeh naye columns add karein)

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String)
    phone = Column(String, nullable=True)
    role = Column(Enum(UserRole), default=UserRole.TENANT)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    is_blocked = Column(Boolean, default=False)
    
    # ✅ EMAIL VERIFICATION & PASSWORD RESET FIELDS
    is_verified = Column(Boolean, default=False)
    verification_token = Column(String, nullable=True, index=True)
    verification_expires = Column(DateTime, nullable=True)
    reset_password_token = Column(String, nullable=True, index=True)
    reset_password_expires = Column(DateTime, nullable=True)

    # Relationships (Existing)
    properties = relationship("Property", back_populates="landlord")
    favorites = relationship("Favorite", back_populates="user")
    inquiries_sent = relationship("Inquiry", foreign_keys="[Inquiry.tenant_id]", back_populates="tenant")
    applications_sent = relationship("RentalApplication", foreign_keys="[RentalApplication.tenant_id]", back_populates="tenant")
    applications_received = relationship("RentalApplication", foreign_keys="[RentalApplication.landlord_id]", back_populates="landlord")
    reviews_given = relationship("Review", foreign_keys="[Review.tenant_id]", back_populates="tenant")

class SessionVersion(Base):
    """Only accounts with a block history need a row."""
    __tablename__ = "session_versions"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    version = Column(Integer, nullable=False)


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"
    __table_args__ = (Index("ix_auth_attempts_bucket_time", "bucket", "occurred_at"),)

    id = Column(BigInteger, primary_key=True)
    bucket = Column(String(64), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


class Property(Base):
    __tablename__ = "properties"
    __table_args__ = (
        UniqueConstraint("id", "landlord_id", name="uq_property_owner"),
        CheckConstraint("version > 0", name="ck_property_version"),
    )
    version = Column(BigInteger, nullable=False, server_default=text("1"), onupdate=text("version + 1"))

    id = Column(Integer, primary_key=True, index=True)
    landlord_id = Column(Integer, ForeignKey("users.id"))
    title = Column(String, index=True)
    description = Column(String)
    property_type = Column(String)
    location = Column(String, index=True)
    city = Column(String, index=True)
    rent = Column(Float, index=True)
    bedrooms = Column(Integer)
    bathrooms = Column(Integer)
    area = Column(Float)
    parking = Column(Boolean, default=False)
    furnished = Column(Boolean, default=False)
    
    status = Column(Enum(PropertyStatus), default=PropertyStatus.DRAFT)
    
    # ✅ NAYE COLUMNS: Listing Lifecycle (30-day expiry)
    published_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    landlord = relationship("User", back_populates="properties")
    images = relationship("PropertyImage", back_populates="property", cascade="all, delete-orphan")
    favorited_by = relationship("Favorite", back_populates="property")
    inquiries = relationship("Inquiry", back_populates="property")
    applications = relationship("RentalApplication", back_populates="property", passive_deletes="all")
    reviews = relationship("Review", back_populates="property", cascade="all, delete-orphan")

class PropertyImage(Base):
    __tablename__ = "property_images"

    id = Column(Integer, primary_key=True, index=True)
    property_id = Column(Integer, ForeignKey("properties.id"))
    image_url = Column(String)

    property = relationship("Property", back_populates="images")

class Favorite(Base):
    __tablename__ = "favorites"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    property_id = Column(Integer, ForeignKey("properties.id", ondelete="CASCADE"))
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="favorites")
    property = relationship("Property", back_populates="favorited_by")

class Inquiry(Base):
    __tablename__ = "inquiries"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("users.id"))
    landlord_id = Column(Integer, ForeignKey("users.id"))
    property_id = Column(Integer, ForeignKey("properties.id"))
    message = Column(String)
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)

    tenant = relationship("User", foreign_keys=[tenant_id], back_populates="inquiries_sent")
    landlord = relationship("User", foreign_keys=[landlord_id])
    property = relationship("Property", back_populates="inquiries")

class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"))
    receiver_id = Column(Integer, ForeignKey("users.id"))
    property_id = Column(Integer, ForeignKey("properties.id"), nullable=True)
    message = Column(String)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    sender = relationship("User", foreign_keys=[sender_id])
    receiver = relationship("User", foreign_keys=[receiver_id])
    property = relationship("Property")

class RentalApplication(Base):
    __tablename__ = "rental_applications"
    __table_args__ = (
        UniqueConstraint("id", "property_id", "tenant_id", "landlord_id", "status",
                         name="uq_application_parties_status"),
        CheckConstraint("version > 0", name="ck_application_version"),
        CheckConstraint("occupants BETWEEN 1 AND 15 AND isfinite(move_in_date)", name="ck_application_terms"),
        Index("ix_application_property_status", "property_id", "status"),
        Index("uq_application_pending", "property_id", "tenant_id", unique=True,
              postgresql_where=text("status = 'PENDING'")),
    )
    version = Column(BigInteger, nullable=False, server_default=text("1"), onupdate=text("version + 1"))
    decided_at = Column(DateTime(timezone=True))
    decision_reason = Column(String)

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    landlord_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    property_id = Column(Integer, ForeignKey("properties.id"), nullable=False)
    
    move_in_date = Column(DateTime, nullable=False)
    occupants = Column(Integer, nullable=False)
    message = Column(String, nullable=True)
    status = Column(Enum(ApplicationStatus), default=ApplicationStatus.PENDING, nullable=False)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    tenant = relationship("User", foreign_keys=[tenant_id], back_populates="applications_sent")
    landlord = relationship("User", foreign_keys=[landlord_id], back_populates="applications_received")
    property = relationship("Property", back_populates="applications")

class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        ForeignKeyConstraint(["rental_id", "property_id", "tenant_id"],
                             ["rentals.id", "rentals.property_id", "rentals.tenant_id"],
                             name="fk_review_rental", ondelete="RESTRICT"),
        CheckConstraint(
            "(verification = 'LEGACY_UNVERIFIED' AND rental_id IS NULL) OR "
            "(verification = 'VERIFIED' AND rental_id IS NOT NULL AND property_id IS NOT NULL "
            "AND tenant_id IS NOT NULL)", name="ck_review_link"),
        Index("uq_review_rental", "rental_id", unique=True, postgresql_where=text("rental_id IS NOT NULL")),
    )
    rental_id = Column(BigInteger)
    verification = Column(String, nullable=False, server_default="LEGACY_UNVERIFIED")

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("users.id"))
    property_id = Column(Integer, ForeignKey("properties.id"))
    rating = Column(Integer)
    comment = Column(String, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)

    tenant = relationship("User", foreign_keys=[tenant_id], back_populates="reviews_given")
    property = relationship("Property", back_populates="reviews")
    
class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    type = Column(String) 
    message = Column(String)
    related_id = Column(Integer, nullable=True)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint("(channel = 'WEBSOCKET' AND subject IS NULL) OR "
                        "(channel = 'EMAIL' AND subject IS NOT NULL AND subject IN "
                        "('Application Approved', 'Application Rejected'))", name="ck_delivery_channel"),
        CheckConstraint("status IN ('PENDING','LEASED','SENT','FAILED','SKIPPED')", name="ck_delivery_status"),
        CheckConstraint("attempts >= 0", name="ck_delivery_attempts"),
        Index("ix_delivery_due", "available_at", "notification_id", "channel",
              postgresql_where=text("status IN ('PENDING','LEASED')")),
    )

    notification_id = Column(Integer, ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True)
    channel = Column(String, primary_key=True)
    recipient_id = Column(Integer, nullable=False)
    subject = Column(String)
    status = Column(String, nullable=False, server_default="PENDING")
    attempts = Column(Integer, nullable=False, server_default=text("0"))
    # For a leased job this is the lease expiry, otherwise the next retry.
    available_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    notification = relationship("Notification")


class Rental(Base):
    __tablename__ = "rentals"
    __table_args__ = (
        # The constant status makes approval part of the referenced application key.
        ForeignKeyConstraint(
            ["application_id", "property_id", "tenant_id", "landlord_id", "application_status"],
            ["rental_applications.id", "rental_applications.property_id", "rental_applications.tenant_id",
             "rental_applications.landlord_id", "rental_applications.status"],
            name="fk_rental_application", ondelete="RESTRICT"),
        ForeignKeyConstraint(["property_id", "landlord_id"], ["properties.id", "properties.landlord_id"],
                             name="fk_rental_owner", ondelete="RESTRICT"),
        UniqueConstraint("application_id", name="uq_rental_application"),
        UniqueConstraint("id", "property_id", "tenant_id", name="uq_rental_reviewer"),
        Index("uq_rental_active", "property_id", unique=True,
              postgresql_where=text("status IN ('RESERVED', 'CONFIRMED')")),
        Index("ix_rental_tenant", "tenant_id", "created_at"),
        Index("ix_rental_landlord", "landlord_id", "created_at"),
        CheckConstraint("application_status = 'APPROVED' AND tenant_id <> landlord_id", name="ck_rental_parties"),
        CheckConstraint("version > 0 AND agreed_rent > 0 AND agreed_rent <> 'NaN' AND isfinite(move_in_date)",
                        name="ck_rental_terms"),
        CheckConstraint(
            "(status IN ('CONFIRMED', 'COMPLETED')) = (confirmed_at IS NOT NULL) AND "
            "(confirmed_at IS NOT NULL) = (tenant_confirmed_at IS NOT NULL AND landlord_confirmed_at IS NOT NULL) "
            "AND confirmed_at >= tenant_confirmed_at AND confirmed_at >= landlord_confirmed_at",
            name="ck_rental_confirmation"),
        CheckConstraint(
            "(status = 'COMPLETED') = (completed_at IS NOT NULL) AND "
            "(completed_at IS NOT NULL) = (tenant_completed_at IS NOT NULL AND landlord_completed_at IS NOT NULL) "
            "AND (confirmed_at IS NOT NULL OR (tenant_completed_at IS NULL AND landlord_completed_at IS NULL)) "
            "AND tenant_completed_at >= confirmed_at AND landlord_completed_at >= confirmed_at "
            "AND completed_at >= tenant_completed_at AND completed_at >= landlord_completed_at",
            name="ck_rental_completion"),
        CheckConstraint(
            "(status = 'CANCELLED') = (cancelled_at IS NOT NULL) AND "
            "(status = 'CANCELLED') = (cancellation_reason IS NOT NULL) AND btrim(cancellation_reason) <> ''",
            name="ck_rental_cancellation"),
    )

    id = Column(BigInteger, Identity(), primary_key=True)
    application_id = Column(Integer, nullable=False)
    application_status = Column(Enum(ApplicationStatus), nullable=False, server_default="APPROVED")
    property_id = Column(Integer, nullable=False)
    tenant_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    landlord_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status = Column(Enum(RentalStatus), nullable=False, server_default="RESERVED")
    agreed_rent = Column(Numeric(14, 2), nullable=False)
    move_in_date = Column(Date, nullable=False)
    tenant_confirmed_at = Column(DateTime(timezone=True))
    landlord_confirmed_at = Column(DateTime(timezone=True))
    confirmed_at = Column(DateTime(timezone=True))
    tenant_completed_at = Column(DateTime(timezone=True))
    landlord_completed_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    cancelled_at = Column(DateTime(timezone=True))
    cancellation_reason = Column(String)
    version = Column(BigInteger, nullable=False, server_default=text("1"), onupdate=text("version + 1"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class LegacyRentalCase(Base):
    __tablename__ = "legacy_rental_cases"
    __table_args__ = (
        UniqueConstraint("application_id", name="uq_case_application"),
        Index("uq_case_unmatched_property", "property_id", unique=True,
              postgresql_where=text("application_id IS NULL")),
        Index("ix_case_open", "property_id", postgresql_where=text("resolved_at IS NULL")),
        CheckConstraint(
            "(issue = 'LEGACY_APPROVAL' AND application_id IS NOT NULL) OR "
            "(issue = 'UNMATCHED_RENTED' AND application_id IS NULL AND property_id IS NOT NULL)",
            name="ck_case_source"),
        CheckConstraint(
            "(resolved_at IS NULL AND resolved_by IS NULL AND evidence_ref IS NULL) OR "
            "(resolved_at IS NOT NULL AND resolved_by IS NOT NULL AND evidence_ref IS NOT NULL "
            "AND btrim(evidence_ref) <> '')", name="ck_case_resolution"),
    )

    id = Column(BigInteger, Identity(), primary_key=True)
    # An orphan approval must remain traceable even without a valid property.
    property_id = Column(Integer, ForeignKey("properties.id", ondelete="RESTRICT"))
    application_id = Column(Integer, ForeignKey("rental_applications.id", ondelete="RESTRICT"))
    issue = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    resolved_at = Column(DateTime(timezone=True))
    resolved_by = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"))
    evidence_ref = Column(String)


@event.listens_for(Base.metadata, "after_create")
def install_application_guards(metadata, connection, tables, **kwargs):
    # Only bootstrap a brand new schema. Existing installs require explicit migrations.
    if {RentalApplication.__table__, Rental.__table__, LegacyRentalCase.__table__}.issubset(tables):
        sql = Path(__file__).resolve().parents[1] / "migrations" / "006_atomic_applications.sql"
        connection.exec_driver_sql(sql.read_text())
