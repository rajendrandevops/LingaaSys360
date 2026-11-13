"""Password-first passkeys and explicitly verified replacement ceremonies."""

import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domains.auth import webauthn_service as service
from app.domains.auth.dependencies import get_current_session, request_ip
from app.domains.auth.freshness import require_recent_mfa
from app.domains.auth.router import verified_mfa_step
from app.domains.auth.service import require_pending_authentication, start_totp_enrollment
from app.models.entities import User


def require_schema(_=Depends(service.enabled), db: Session = Depends(get_db)):
    if db.get_bind().dialect.name != "sqlite":
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if revision not in {"c7f31a9b2e60", "e6b4a92f7c31"}:
            service.fail("webauthn_migration_required", 503)


router = APIRouter(tags=["passkeys"], dependencies=[Depends(require_schema)])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Proof(Strict):
    proof_id: uuid.UUID


class Code(Strict):
    code: str = Field(min_length=6, max_length=32)


class Verification(Strict):
    challenge_id: uuid.UUID
    credential: dict

    @field_validator("credential")
    @classmethod
    def bounded_credential(cls, value):
        if (
            not isinstance(value.get("id"), str)
            or not 1 <= len(value["id"]) <= 1400
            or value.get("type") != "public-key"
            or not isinstance(value.get("rawId"), str)
            or not isinstance(value.get("response"), dict)
            or not isinstance(value["response"].get("clientDataJSON"), str)
        ):
            raise ValueError("Invalid credential shape")
        return value


class Pending(Strict):
    pending_token: str = Field(min_length=20, max_length=200)


class LoginVerification(Pending, Verification):
    pass


@router.post("/auth/webauthn/proof/code", dependencies=[Depends(require_recent_mfa)])
def code_proof(
    payload: Code,
    request: Request,
    current=Depends(get_current_session),
    db: Session = Depends(get_db),
):
    return {"data": service.proof_code(db, *current, payload.code, request_ip(request))}


@router.post("/auth/webauthn/proof/options", dependencies=[Depends(require_recent_mfa)])
def proof_options(current=Depends(get_current_session), db: Session = Depends(get_db)):
    return {"data": service.assertion_options(db, current[0], session=current[1])}


@router.post("/auth/webauthn/proof/verify", dependencies=[Depends(require_recent_mfa)])
def proof_verify(
    payload: Verification,
    request: Request,
    current=Depends(get_current_session),
    db: Session = Depends(get_db),
):
    return {
        "data": service.verify_assertion(
            db,
            current[0],
            payload.challenge_id,
            payload.credential,
            request_ip(request),
            session=current[1],
        )
    }


@router.post("/auth/webauthn/registration/options", dependencies=[Depends(require_recent_mfa)])
def registration_options(
    payload: Proof, current=Depends(get_current_session), db: Session = Depends(get_db)
):
    return {"data": service.registration_options(db, *current, payload.proof_id)}


@router.post("/auth/webauthn/registration/verify", dependencies=[Depends(require_recent_mfa)])
def registration_verify(
    payload: Verification,
    request: Request,
    current=Depends(get_current_session),
    db: Session = Depends(get_db),
):
    return {
        "data": service.verify_registration(
            db, *current, payload.challenge_id, payload.credential, request_ip(request)
        )
    }


@router.post("/auth/webauthn/totp/start", dependencies=[Depends(require_recent_mfa)])
def switch_totp(
    payload: Proof,
    request: Request,
    current=Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    service.claim(db, user, payload.proof_id, "manage", session=session, grant=True)
    return {
        "data": start_totp_enrollment(
            db, user, request_ip(request), session=session, verified_method_switch=True
        )
    }


def password_pending(db, token):
    pending = require_pending_authentication(db, token, required_action="second_factor")
    user = db.get(User, pending.user_id)
    if pending.method != "webauthn" or user.two_factor_method != "webauthn":
        service.fail("webauthn_not_active", 409)
    return user, pending


@router.post("/auth/challenge/webauthn/options")
def login_options(payload: Pending, db: Session = Depends(get_db)):
    user, pending = password_pending(db, payload.pending_token)
    return {"data": service.assertion_options(db, user, pending=pending)}


@router.post("/auth/challenge/webauthn/verify")
def login_verify(
    payload: LoginVerification, request: Request, response: Response, db: Session = Depends(get_db)
):
    user, pending = password_pending(db, payload.pending_token)
    service.verify_assertion(
        db, user, payload.challenge_id, payload.credential, request_ip(request), pending=pending
    )
    return {"data": verified_mfa_step(db, user, request, response)}
