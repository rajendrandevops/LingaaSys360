"""Managed lifecycle APIs. No seeded policy; PostgreSQL only, no native dispatch."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domains.auth.dependencies import get_current_session, require_super_admin
from app.domains.auth.freshness import require_recent_mfa

from . import service
from .schemas import BrokerCall, Issue

router = APIRouter(prefix="/installer-lifecycle", tags=["managed-installer"])


def transaction(db, function, *args):
    try:
        row = function(db, *args)
        db.commit()
    except IntegrityError:
        db.rollback()
        service.deny("installer_transaction_conflict", 409)
    return {"data": service.describe(row)}


@router.post(
    "/operations", dependencies=[Depends(require_super_admin), Depends(require_recent_mfa)]
)
def issue(payload: Issue, db: Session = Depends(get_db), current=Depends(get_current_session)):
    return transaction(db, service.issue, payload, *current)


@router.post(
    "/operations/{operation_id}/revoke",
    dependencies=[Depends(require_super_admin), Depends(require_recent_mfa)],
)
def revoke(operation_id: UUID, db: Session = Depends(get_db), current=Depends(get_current_session)):
    return transaction(db, service.revoke, operation_id, current[0])


@router.post("/start")
def start(payload: BrokerCall, db: Session = Depends(get_db)):
    # Signed broker + current device credential, never browser/MSI properties.
    return transaction(db, service.claim, payload)


@router.post("/outcome")
def outcome(payload: BrokerCall, db: Session = Depends(get_db)):
    return transaction(db, service.outcome, payload)


@router.post("/bind")
def bind(payload: BrokerCall, db: Session = Depends(get_db)):
    return transaction(db, service.bind, payload)


@router.post("/status")
def inspect(payload: BrokerCall, db: Session = Depends(get_db)):
    return transaction(db, service.inspect, payload)
