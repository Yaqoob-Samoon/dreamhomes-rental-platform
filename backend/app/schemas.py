from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, FiniteFloat, field_validator, with_config
from typing_extensions import TypedDict
from typing import Annotated, Literal, Optional
from datetime import date, datetime, timezone
from decimal import Decimal
from .models import UserRole, ApplicationStatus, RentalStatus

# User Schemas
class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str
    phone: Optional[str] = None
    role: Literal[UserRole.TENANT, UserRole.LANDLORD] = UserRole.TENANT

class ORMResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegistrationReceipt(ORMResponse):
    role: UserRole


class PublicReviewer(ORMResponse):
    name: str


class AccountIdentity(ORMResponse):
    id: int
    name: str
    email: str
    role: UserRole


class CurrentUserResponse(AccountIdentity):
    phone: Optional[str] = None
    is_verified: bool
    created_at: datetime


class AdminUserResponse(AccountIdentity):
    is_blocked: bool


# Token Schemas
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    email: Optional[str] = None

# --- Property Schemas ---
# Match PostgreSQL INTEGER and JSON-serializable floating point values.
PropertyCount = Annotated[int, Field(ge=-(2**31), lt=2**31)]


class PropertyBase(BaseModel):
    title: str
    description: str
    property_type: str
    location: str
    city: str
    rent: FiniteFloat
    bedrooms: PropertyCount
    bathrooms: PropertyCount
    area: FiniteFloat
    parking: bool = False
    furnished: bool = False

class PropertyCreate(PropertyBase):
    model_config = {"extra": "forbid"}

class PublicImage(ORMResponse):
    image_url: str


class PropertyImageResponse(PublicImage):
    id: int


class ImageUploadResponse(BaseModel):
    message: str
    images: list[PropertyImageResponse]


class ListingFields(PropertyBase, ORMResponse):
    id: int
    landlord_id: int  # Chat routing only. Never serialize the landlord relationship.
    status: str


class PublicPropertyResponse(ListingFields):
    images: list[PublicImage]


class ManagedPropertyResponse(ListingFields):
    images: list[PropertyImageResponse]
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None
    expires_at: datetime | None


class VersionedManagedPropertyResponse(ManagedPropertyResponse):
    version: int


class AssistantResponse(BaseModel):
    reply: str
    properties: list[PublicPropertyResponse]


@with_config(ConfigDict(extra="forbid"))
class PropertyUpdate(TypedDict, total=False):
    """Keys may be omitted. Every supplied value must satisfy the listing contract."""
    title: str
    description: str
    property_type: str
    location: str
    city: str
    rent: FiniteFloat
    bedrooms: PropertyCount
    bathrooms: PropertyCount
    area: FiniteFloat
    parking: bool
    furnished: bool


# --- Inquiry Schemas ---
class InquiryCreate(BaseModel):
    message: str

class InquiryResponse(ORMResponse):
    id: int
    property_id: int
    tenant_id: int
    landlord_id: int
    message: str
    status: str
    created_at: datetime

# --- Message Schemas ---
class MessageResponse(ORMResponse):
    id: int
    sender_id: int
    receiver_id: int
    property_id: Optional[int] = None
    message: str
    created_at: datetime
    is_read: bool


class ConversationResponse(BaseModel):
    other_user_id: int
    other_user_name: str
    last_message: str
    property_id: int | None
    unread_count: int


# --- Rental Applications ---
class ApplicationCreate(BaseModel):
    move_in_date: datetime
    occupants: Annotated[int, Field(strict=True, ge=1, le=15)]
    message: Optional[str] = None


class ApplicationVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(strict=True, ge=1)]


class ApplicationUpdate(ApplicationVersion):
    # The existing dashboard can decide only an untouched application.
    version: Annotated[int, Field(strict=True, ge=1)] = 1
    status: Literal[ApplicationStatus.APPROVED, ApplicationStatus.REJECTED]


class ApplicationResponse(ORMResponse):
    id: int
    property_id: int
    move_in_date: datetime
    occupants: int
    message: Optional[str] = None
    status: ApplicationStatus
    created_at: datetime
    updated_at: datetime

class VersionedApplicationResponse(ApplicationResponse):
    version: int


class RentalVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(strict=True, ge=1)]


class RentalCancellation(RentalVersion):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def valid_reason(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError("Invalid cancellation reason")
        return value.strip()


RentalTime = Annotated[datetime, AfterValidator(lambda value: value.astimezone(timezone.utc))]


class RentalResponse(ORMResponse):
    id: int
    application_id: int
    property_id: int
    status: RentalStatus
    version: int
    agreed_rent: Decimal
    move_in_date: date
    tenant_confirmed_at: RentalTime | None
    landlord_confirmed_at: RentalTime | None
    confirmed_at: RentalTime | None
    tenant_completed_at: RentalTime | None
    landlord_completed_at: RentalTime | None
    completed_at: RentalTime | None
    cancelled_at: RentalTime | None
    cancellation_reason: str | None


class ReviewCreate(RentalVersion):
    rental_id: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
    rating: Annotated[int, Field(strict=True, ge=1, le=5)]
    comment: str = Field(pattern=r"^[^\x00]*$")


class ReviewResponse(ORMResponse):
    id: int
    property_id: int
    rating: int
    comment: str | None
    created_at: datetime
    verification: Literal["LEGACY_UNVERIFIED", "VERIFIED"]
    tenant: PublicReviewer
    is_mine: bool = False

# Naya top-level schema Notifications ke liye
class NotificationResponse(ORMResponse):
    id: int
    type: str
    message: str
    related_id: Optional[int] = None
    is_read: bool
    created_at: datetime

# === NAYE SCHEMAS: Password Reset ke liye ===
class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

# ... (Baqi code waisa hi rahega) ...

# === NAYE SCHEMAS: OTP Verification ke liye ===
class OTPVerifyRequest(BaseModel):
    email: EmailStr
    otp: str

class OTPResendRequest(BaseModel):
    email: EmailStr

# === AI Rent Predictor Schemas ===
class RentPredictionRequest(BaseModel):
    city: str
    area: float
    bedrooms: int
    bathrooms: int
    furnished: bool = False
    parking: bool = False

class RentPredictionResponse(BaseModel):
    estimated_rent: float
    price_range_min: float
    price_range_max: float

