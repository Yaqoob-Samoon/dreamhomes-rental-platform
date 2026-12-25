import secrets
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from ..dependencies import account_by_email, get_current_user, require_active

from .. import models, schemas
from ..core.database import get_db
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
    user = db.query(models.User).filter(models.User.email == request.email).with_for_update().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    if user.is_verified:
        return {"message": "Account is already verified."}
        
    if not user.verification_token or user.verification_token != request.otp:
        raise HTTPException(status_code=400, detail="Invalid OTP code.")
        
    if user.verification_expires is None or user.verification_expires <= datetime.utcnow():
        raise HTTPException(status_code=400, detail="OTP has expired. Please request a new one.")
        
    user.is_verified = True
    user.verification_token = None
    user.verification_expires = None
    db.commit()
    return {"message": "Email verified successfully! You can now log in."}

# 3. RESEND OTP
@router.post("/resend-otp")
def resend_otp(request: schemas.OTPResendRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == request.email).with_for_update().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.is_verified:
        return {"message": "Account is already verified."}
        
    new_otp = issue_otp(user)
    db.commit()
    
    background_tasks.add_task(send_otp_email, user.email, new_otp)
    return {"message": "A new OTP has been sent to your email."}

# 4. LOGIN (Strict Verification Check)
@router.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    account = account_by_email(db, form_data.username)
    if not account or not verify_password(form_data.password, account[0].password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    user, version = account
    require_active(user)
    access_token = create_access_token(data={
        "sub": user.email, "role": user.role.value, "session_version": version or 0,
    })
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/users/me", response_model=schemas.CurrentUserResponse)
def get_current_user_info(user: models.User = Depends(get_current_user)):
    return user


# === FORGOT & RESET PASSWORD ENDPOINTS ===

@router.post("/forgot-password")
def forgot_password(request: schemas.ForgotPasswordRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == request.email).with_for_update().first()
    if user:
        reset_token = secrets.token_urlsafe(32)
        user.reset_password_token = reset_token
        user.reset_password_expires = datetime.utcnow() + timedelta(hours=1)
        db.commit()
        
        background_tasks.add_task(send_reset_password_email, user.email, reset_token)
        
    # Security best practice: Hamesha same message return karein taake koi guess na kar sake ke email system mein hai ya nahi
    return {"message": "If that email is registered, a password reset link has been sent."}

@router.post("/reset-password")
def reset_password(request: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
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
    db.commit()
    
    return {"message": "Password has been reset successfully. You can now log in."}