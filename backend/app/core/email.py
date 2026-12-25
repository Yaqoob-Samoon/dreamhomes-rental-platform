import logging
import smtplib
from email.message import EmailMessage
import os
from dotenv import load_dotenv

from .config import settings

# ✅ NAYA: Ensure environment variables are loaded
load_dotenv()

def send_email_sync(to_email: str, subject: str, body: str, delivery_id: str | None = None) -> bool:
    smtp_server = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", 587))
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")

    if not smtp_user or not smtp_pass:
        print("SMTP credentials missing. Email skipped.")
        return False

    msg = EmailMessage()
    msg.set_content(body)
    msg['Subject'] = subject
    msg['From'] = f"DreamHomes <{smtp_user}>"
    msg['To'] = to_email
    if delivery_id:
        msg['Message-ID'] = f'<{delivery_id}@dreamhomes.invalid>'

    try:
        with smtplib.SMTP(smtp_server, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            refused = server.send_message(msg, to_addrs=[to_email])
        return not refused
    except Exception as e:
        logging.getLogger(__name__).error("Email delivery failed (%s)", type(e).__name__)
        return False

def send_otp_email(to_email: str, otp: str):
    subject = "Your DreamHomes Verification Code"
    body = f"Welcome to DreamHomes!\n\nYour 6-digit verification code is: {otp}\n\nThis code will expire in 10 minutes. Do not share it with anyone."
    send_email_sync(to_email, subject, body)

def send_reset_password_email(to_email: str, token: str):
    reset_link = f"{settings.FRONTEND_URL}/reset-password?token={token}"
    subject = "Reset your DreamHomes Password"
    body = f"You requested a password reset.\n\nClick the link below to set a new password:\n{reset_link}\n\nThis link will expire in 1 hour."
    send_email_sync(to_email, subject, body)