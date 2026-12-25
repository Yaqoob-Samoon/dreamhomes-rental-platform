import re
from typing import Annotated

from pydantic import AfterValidator, AnyHttpUrl, ConfigDict, PositiveInt, field_validator
from pydantic_settings import BaseSettings, NoDecode


def validate_origin(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[::1\])(?::[0-9]+)?/?", value):
        raise ValueError("Expected a single HTTP(S) origin without credentials or paths")
    url = AnyHttpUrl(value)
    if url.scheme == "http" and url.host not in {"localhost", "127.0.0.1", "[::1]"}:
        raise ValueError("Use HTTPS outside local development")
    return str(url).rstrip("/")


Origin = Annotated[str, AfterValidator(validate_origin)]


class Settings(BaseSettings):
    PROJECT_NAME: str = "DreamHomes API"
    VERSION: str = "1.0.0"
    
    # Security
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    
    LOGIN_FAILURE_LIMIT: PositiveInt = 5
    LOGIN_WINDOW_SECONDS: PositiveInt = 900
    OTP_FAILURE_LIMIT: PositiveInt = 5
    OTP_WINDOW_SECONDS: PositiveInt = 600
    OTP_RESEND_COOLDOWN_SECONDS: PositiveInt = 60
    OTP_RESEND_LIMIT: PositiveInt = 5
    OTP_RESEND_WINDOW_SECONDS: PositiveInt = 3600
    RESET_REQUEST_LIMIT: PositiveInt = 3
    RESET_REQUEST_WINDOW_SECONDS: PositiveInt = 900

    # Database
    DATABASE_URL: str
    
    # Cloudinary
    CLOUDINARY_CLOUD_NAME: str
    CLOUDINARY_API_KEY: str
    CLOUDINARY_API_SECRET: str
    
    # Naye SMTP aur Frontend variables
    SMTP_SERVER: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASS: str = ""
    FRONTEND_URL: Origin = "http://localhost:5173"
    CORS_ORIGINS: Annotated[list[Origin], NoDecode] = ["http://localhost:5173"]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_origins(cls, value):
        return value.split(",") if isinstance(value, str) else value
    
    # extra="ignore" add kiya gaya hai taake kisi bhi extra .env variable se server crash na ho
    model_config = ConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True)

settings = Settings()