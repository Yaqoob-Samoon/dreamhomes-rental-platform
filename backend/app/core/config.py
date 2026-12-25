from pydantic_settings import BaseSettings
from pydantic import ConfigDict, PositiveInt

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
    FRONTEND_URL: str = "http://localhost:5173"
    
    # extra="ignore" add kiya gaya hai taake kisi bhi extra .env variable se server crash na ho
    model_config = ConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()