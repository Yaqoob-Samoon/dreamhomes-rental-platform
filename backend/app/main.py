import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi.exceptions import RequestValidationError
from .core.rate_limits import purge_expired_attempts
from .core.privacy import PrivacyMiddleware, redact_query, validation_error
from .core.config import settings
from .core.cloudinary_config import configure_cloudinary
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
# ✅ SessionLocal yahan import kiya gaya hai
from .core.database import engine, Base, SessionLocal
from . import models, outbox, property_lifecycle
from .routers import auth, properties, admin, chat, applications, reviews, notifications, rentals, dashboard

# ✅ Naye imports APScheduler aur datetime ke liye
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime

# Create database tables
Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(app):
    scheduler = BackgroundScheduler()
    scheduler.add_job(check_expired_properties, 'interval', hours=1,
                      kwargs={"loop": asyncio.get_running_loop()})
    scheduler.add_job(poll_notifications, 'interval', seconds=10,
                      kwargs={"loop": asyncio.get_running_loop()}, max_instances=1, coalesce=True)
    scheduler.add_job(purge_expired_attempts, 'interval', hours=1)
    scheduler.start()
    try:
        yield
    finally:
        if scheduler.running:
            await asyncio.to_thread(scheduler.shutdown)


app = FastAPI(
    lifespan=lifespan,
    title="Rental Platform API",
    description="Rental property platform with AI features",
    version="1.0.0"
)

# App define karne ke baad call karein
configure_cloudinary()

for name in ("uvicorn.access", "uvicorn.error"):
    logging.getLogger(name).addFilter(redact_query)

app.add_exception_handler(RequestValidationError, validation_error)
app.add_middleware(PrivacyMiddleware)

# Yeh CORS middleware frontend (React) ko backend se connect hone ki ijazat dega
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    expose_headers=["Retry-After"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers ko include karein
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(properties.router, prefix="/api/properties", tags=["Properties"])
app.include_router(admin.router, prefix="/api", tags=["Admin Moderation"]) 
app.include_router(chat.router, prefix="/api")
app.include_router(applications.router, prefix="/api/applications", tags=["Applications"])
app.include_router(dashboard.router, prefix="/api", tags=["Dashboard"])
app.include_router(rentals.router, prefix="/api/rentals", tags=["Rentals"])
app.include_router(reviews.router, prefix="/api", tags=["Reviews"]) 
app.include_router(notifications.router, prefix="/api/notifications", tags=["Notifications"]) 

def poll_notifications(loop):
    # Wait in the scheduler thread so this worker runs only one periodic poll at once.
    asyncio.run_coroutine_threadsafe(outbox.dispatch(), loop).result()


def expire_property(property_id, loop=None):
    with SessionLocal.begin() as db:
        notification_id = property_lifecycle.expire_locked(db, property_id)
    if notification_id and loop is not None:
        # APScheduler runs in a worker thread. WebSockets belong to the ASGI loop.
        try:
            loop.call_soon_threadsafe(
                lambda: asyncio.create_task(outbox.dispatch([notification_id])))
        except RuntimeError:
            logging.getLogger(__name__).warning("Expiry notification loop unavailable")
    return notification_id is not None


def check_expired_properties(loop=None):
    try:
        with SessionLocal() as db:
            candidates = db.query(models.Property.id).filter(
                models.Property.status == models.PropertyStatus.PUBLISHED,
                models.Property.expires_at <= datetime.utcnow()
            ).order_by(models.Property.id).all()
    except Exception:
        raise RuntimeError("Listing expiry scan failed") from None

    failed = False
    for pid, in candidates:
        try:
            expire_property(pid, loop)
        except Exception as exc:
            failed = True
            logging.getLogger(__name__).error("Listing expiry failed (%s)", type(exc).__name__)
    if failed:
        raise RuntimeError("Listing expiry failed")


@app.get("/")
def root():
    return {
        "message": "Rental Platform API is running"
    }

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy"
    }