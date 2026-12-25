import secrets
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from ..dependencies import account_by_email, get_current_user, require_active, revoke_sessions

from .chat import manager
from .. import models, schemas
from ..core.config import settings
from ..core.database import get_db
from ..core.rate_limits import AttemptWindow
from ..core.security import get_password_hash, verify_password, create_access_token
from ..core.email import send_otp_email, send_reset_password_email

router = APIRouter()

def issue_otp(user: models.User) -> str:
    code = str(100000 + secrets.randbelow(900000))
    while code == user.verification_token:
        code = str(100000 + secrets.randbelow(900000))
    user.verification_token = code
    user.verification_expires = datetime.utcnow() + timedelta(minutes=10)
    return code


# 1. REGISTER (OTP Generate & Send)
@router.post("/register", response_model=schemas.RegistrationReceipt, status_code=status.HTTP_201_CREATED)
def register(user: schemas.UserCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.email == user.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    hashed_password = get_password_hash(user.password)
    
    new_user = models.User(
        name=user.name,
        email=user.email,
        password_hash=hashed_password,
        phone=user.phone,
        role=user.role,
        is_verified=False,
    )
    otp_code = issue_otp(new_user)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    background_tasks.add_task(send_otp_email, new_user.email, otp_code)
    return new_user

# 2. VERIFY OTP
@router.post("/verify-otp")
def verify_otp(request: schemas.OTPVerifyRequest, db: Session = Depends(get_db)):
    failures = AttemptWindow(db, "verify", request.email, settings.OTP_FAILURE_LIMIT,
                             settings.OTP_WINDOW_SECONDS)
    failures.enforce()
    user = db.query(models.User).filter(models.User.email == request.email).with_for_update().first()
    if not user:
        failures.reject(HTTPException(status_code=404, detail="User not found"))
        
    if user.is_verified:
        return {"message": "Account is already verified."}
        
    if not user.verification_token or user.verification_token != request.otp:
        failures.reject(HTTPException(status_code=400, detail="Invalid OTP code."))
        
    if user.verification_expires is None or user.verification_expires <= datetime.utcnow():
        failures.reject(HTTPException(status_code=400, detail="OTP has expired. Please request a new one."))
        
    failures.clear()
    user.is_verified = True
    user.verification_token = None
    user.verification_expires = None
    db.commit()
    return {"message": "Email verified successfully! You can now log in."}

# 3. RESEND OTP
@router.post("/resend-otp")
def resend_otp(request: schemas.OTPResendRequest, response: Response, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    resends = AttemptWindow(db, "resend", request.email, settings.OTP_RESEND_LIMIT,
                            settings.OTP_RESEND_WINDOW_SECONDS, settings.OTP_RESEND_COOLDOWN_SECONDS)
    resends.enforce()
    user = db.query(models.User).filter(models.User.email == request.email).with_for_update().first()
    if not user:
        resends.reject(HTTPException(status_code=404, detail="User not found"))
    if user.is_verified:
        return {"message": "Account is already verified."}
        
    resends.record()
    new_otp = issue_otp(user)
    db.commit()
    
    response.headers["Retry-After"] = str(resends.next_wait)
    background_tasks.add_task(send_otp_email, user.email, new_otp)
    return {"message": "A new OTP has been sent to your email."}

# 4. LOGIN (Strict Verification Check)
@router.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    failures = AttemptWindow(db, "login", form_data.username, settings.LOGIN_FAILURE_LIMIT,
                             settings.LOGIN_WINDOW_SECONDS)
    failures.enforce()
    account = account_by_email(db, form_data.username)
    if not account or not verify_password(form_data.password, account[0].password_hash):
        failures.reject(HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ))

    user, version = account
    require_active(user)
    access_token = create_access_token(data={
        "sub": user.email, "role": user.role.value, "session_version": version or 0,
    })
    failures.clear()
    db.commit()
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/users/me", response_model=schemas.CurrentUserResponse)
def get_current_user_info(user: models.User = Depends(get_current_user)):
    return user


# === FORGOT & RESET PASSWORD ENDPOINTS ===

@router.post("/forgot-password")
def forgot_password(request: schemas.ForgotPasswordRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    response = {"message": "If that email is registered, a password reset link has been sent."}
    requests = AttemptWindow(db, "recovery", request.email, settings.RESET_REQUEST_LIMIT,
                             settings.RESET_REQUEST_WINDOW_SECONDS)
    if requests.retry_after:
        return response

    requests.record()
    user = db.query(models.User).filter(models.User.email == request.email).with_for_update().first()
    if user:
        reset_token = secrets.token_urlsafe(32)
        user.reset_password_token = reset_token
        user.reset_password_expires = datetime.utcnow() + timedelta(hours=1)
    db.commit()
    if user:
        background_tasks.add_task(send_reset_password_email, request.email, reset_token)
    return response


@router.post("/reset-password")
def reset_password(request: schemas.ResetPasswordRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(
        models.User.reset_password_token == request.token
    ).with_for_update().first()

    # Evaluate expiry after waiting for the lock, including concurrent redemptions.
    if (not user or not request.token or user.reset_password_expires is None
            or user.reset_password_expires <= datetime.utcnow()):
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")
        
    user.password_hash = get_password_hash(request.new_password)
    user.reset_password_token = None
    user.reset_password_expires = None
    user_id = user.id
    revoke_sessions(db, user_id)
    db.commit()
    background_tasks.add_task(manager.revalidate, user_id)
    
    return {"message": "Password has been reset successfully. You can now log in."}