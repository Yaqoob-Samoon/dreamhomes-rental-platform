from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from typing import List
from .. import models, schemas
from ..core.database import get_db
from ..dependencies import optional_viewer_id, oauth2_scheme
from .. import property_policy as policy
from .applications import command
from .rentals import locked_rental, commit_notice

router = APIRouter()


@router.post("/properties/{property_id}/reviews", response_model=schemas.ReviewResponse, status_code=status.HTTP_201_CREATED)
def create_review(property_id: int, review: schemas.ReviewCreate, tasks: BackgroundTasks,
                  db: Session = Depends(get_db), current_user: models.User = Depends(policy.tenant),
                  token: str = Depends(oauth2_scheme)):
    with command(db, "Review"):
        row, _ = locked_rental(db, token, current_user, review.rental_id, review.version, property_id)
        if row.status not in (models.RentalStatus.CONFIRMED, models.RentalStatus.COMPLETED):
            raise HTTPException(409, "A confirmed rental is required")
        if db.query(models.Review.id).filter_by(rental_id=row.id).first():
            raise HTTPException(409, "Rental already reviewed")
        entry = models.Review(tenant_id=current_user.id, property_id=property_id, rental_id=row.id,
                              verification="VERIFIED", rating=review.rating, comment=review.comment)
        db.add(entry)
        db.flush()
        return commit_notice(db, tasks, review_view(entry, current_user.id), row.landlord_id,
                             "NEW_REVIEW", f"New {entry.rating}-star review received on property #{property_id}.",
                             property_id)


def review_view(review, viewer_id):
    return schemas.ReviewResponse.model_validate(review).model_copy(
        update={"is_mine": viewer_id is not None and review.tenant_id == viewer_id}
    )


@router.get("/properties/{property_id}/reviews", response_model=List[schemas.ReviewResponse])
def get_property_reviews(property_id: int, db: Session = Depends(get_db),
                         viewer_id: int | None = Depends(optional_viewer_id)):
    policy.require_public(db, property_id)
    # joinedload use kiya hai taake N+1 query problem na aaye jab tenant ki details fetch hon
    reviews = db.query(models.Review).options(joinedload(models.Review.tenant)).filter(
        models.Review.property_id == property_id
    ).order_by(models.Review.created_at.desc()).all()
    
    return [review_view(review, viewer_id) for review in reviews]
