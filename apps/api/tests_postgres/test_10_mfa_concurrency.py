"""Independent connections, real row-lock contention, and durable security assertions.

Calls the production route/service functions and session dependency, using real
PostgreSQL commits. Only the clock and deliberate INSERT-failure hook are controlled.
"""

import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, hash_token, protect_secret
from app.domains.auth import router, service
from app.domains.auth.dependencies import get_current_session
from app.domains.auth.recovery import reset_user_two_factor
from app.domains.auth.schemas import ChallengeVerifyRequest
from app.domains.auth.state import invalidate_security, lock_user
from app.models.entities import (
    AuthSession,
    PendingAuthentication,
    RecoveryCode,
    TotpEnrollment,
    User,
)

STEP = 2_000_000_000 // 30


def request(method="POST"):
    return Request(
        {"type": "http", "method": method, "headers": [], "client": ("127.0.0.1", 12345)}
    )


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(service, "time", SimpleNamespace(time=lambda: STEP * 30))


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(secrets.token_urlsafe(40))


@pytest.fixture
def account(sessions, password_hash):
    def create(*, enrolled=True, required=True):
        secret = service._new_totp_secret()
        with sessions() as db:
            user = User(
                username=f"race-{uuid.uuid4().hex}",
                display_name="Synthetic MFA race",
                password_hash=password_hash,
                two_factor_required=required,
                two_factor_method="totp" if enrolled else None,
            )
            db.add(user)
            db.flush()
            if enrolled:
                db.add(
                    TotpEnrollment(
                        user_id=user.id,
                        secret_ciphertext=protect_secret(secret),
                        verified_at=datetime.now(UTC),
                        last_accepted_step=STEP - 1,
                    )
                )
            db.commit()
            return user.id, secret

    return create


def challenge(sessions, uid, action="second_factor"):
    with sessions() as db:
        user = lock_user(db, uid)
        token, pending = service.create_pending_authentication(
            db, user, required_action=action, method="totp", source_ip=None, user_agent=None
        )
        return token, pending.id


def verify(sessions, token, code, *, enrollment=False):
    with sessions() as db:
        try:
            fn = router.challenge_totp_verify if enrollment else router.verify_challenge
            result = fn(ChallengeVerifyRequest(pending_token=token, code=code), request(), db)
            return 200, result["data"]
        except HTTPException as exc:
            db.rollback()
            return exc.status_code, None


def session_status(sessions, token):
    with sessions() as db:
        try:
            get_current_session(
                request("GET"), HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), db
            )
            return 200
        except HTTPException as exc:
            return exc.status_code


def contend(sessions, engine, uid, functions, *, after_blocked=None):
    """Prove every worker actually waits on the production account row lock."""
    barrier = Barrier(len(functions) + 1)

    def work(fn):
        barrier.wait(timeout=10)
        return fn()

    with sessions() as blocker, ThreadPoolExecutor(max_workers=len(functions)) as workers:
        lock_user(blocker, uid)
        futures = [workers.submit(work, fn) for fn in functions]
        try:
            barrier.wait(timeout=10)
            deadline = time.monotonic() + 10
            observed = 0
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
                while time.monotonic() < deadline:
                    observed = observer.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                            "AND cardinality(pg_blocking_pids(pid)) > 0"
                        )
                    ).scalar_one()
                    if observed >= len(functions):
                        break
                    time.sleep(0.02)
            assert observed >= len(functions), "Did not observe actual PostgreSQL lock contention"
            if after_blocked:
                after_blocked()
        finally:
            blocker.rollback()
        return [future.result(timeout=20) for future in futures]


def assert_one_session(sessions, uid, results):
    assert sorted(status for status, _ in results)[-1] != 500
    assert sum(status == 200 for status, _ in results) == 1
    with sessions() as db:
        rows = db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()
        assert len(rows) == 1
        user = db.get(User, uid)
        assert rows[0].authentication_strength == "mfa"
        assert rows[0].security_generation == user.security_generation
    winner = next(data for status, data in results if status == 200)
    assert session_status(sessions, winner["access_token"]) == 200


def test_double_challenge_redemption(sessions, pg_engine, account):
    uid, secret = account()
    token, pending_id = challenge(sessions, uid)
    code = service._totp_code(secret, STEP)
    results = contend(sessions, pg_engine, uid, [lambda: verify(sessions, token, code)] * 2)
    assert sorted(status for status, _ in results) == [200, 401]
    assert_one_session(sessions, uid, results)
    with sessions() as db:
        assert db.get(PendingAuthentication, pending_id).consumed_at is not None
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == uid))
        assert enrollment.last_accepted_step == STEP


@pytest.mark.parametrize("credential", ["recovery", "totp"])
def test_single_use_across_independent_challenges(sessions, pg_engine, account, credential):
    uid, secret = account()
    code = (
        f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}"
        if credential == "recovery"
        else service._totp_code(secret, STEP)
    )
    if credential == "recovery":
        with sessions() as db:
            db.add(RecoveryCode(user_id=uid, code_hash=hash_token(code)))
            db.commit()
    first, first_id = challenge(sessions, uid)
    second, second_id = challenge(sessions, uid)
    results = contend(
        sessions,
        pg_engine,
        uid,
        [lambda: verify(sessions, first, code), lambda: verify(sessions, second, code)],
    )
    assert sorted(status for status, _ in results) == [200, 400]
    assert_one_session(sessions, uid, results)
    with sessions() as db:
        challenges = [db.get(PendingAuthentication, id_) for id_ in (first_id, second_id)]
        assert sum(row.consumed_at is not None for row in challenges) == 1
        assert sum(row.attempt_count for row in challenges) == 1
        if credential == "recovery":
            assert (
                db.scalar(select(RecoveryCode).where(RecoveryCode.user_id == uid)).used_at
                is not None
            )
        else:
            assert (
                db.scalar(
                    select(TotpEnrollment).where(TotpEnrollment.user_id == uid)
                ).last_accepted_step
                == STEP
            )
    loser = first if results[0][0] != 200 else second
    assert verify(sessions, loser, code)[0] == 400


def start_setup(sessions, uid):
    token, pending_id = challenge(sessions, uid, "two_factor_enrollment")
    with sessions() as db:
        pending = service.require_pending_authentication(
            db, token, required_action="two_factor_enrollment"
        )
        setup = service.start_totp_enrollment(db, db.get(User, uid), None, pending=pending)
        secret = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
    return token, pending_id, secret


def test_repeated_enrollment_confirmation_cannot_regenerate_codes(sessions, pg_engine, account):
    uid, _ = account(enrolled=False)
    token, pending_id, secret = start_setup(sessions, uid)
    code = service._totp_code(secret, STEP)
    results = contend(
        sessions, pg_engine, uid, [lambda: verify(sessions, token, code, enrollment=True)] * 2
    )
    assert sorted(status for status, _ in results) == [200, 401]
    assert_one_session(sessions, uid, results)
    winner = next(data for status, data in results if status == 200)
    with sessions() as db:
        rows = db.scalars(select(RecoveryCode).where(RecoveryCode.user_id == uid)).all()
        assert len(rows) == 10
        assert {row.code_hash for row in rows} == {
            hash_token(value) for value in winner["recovery_codes"]
        }
        assert db.get(User, uid).two_factor_required is True
        assert db.get(User, uid).security_generation == 1
        assert db.get(PendingAuthentication, pending_id).consumed_at is not None
    assert verify(sessions, token, code, enrollment=True)[0] == 401


@pytest.mark.parametrize("change", ["reset", "policy"])
@pytest.mark.parametrize("enrollment", [False, True])
def test_verification_racing_security_change(sessions, pg_engine, account, change, enrollment):
    uid, secret = account(enrolled=not enrollment, required=change == "reset")
    if enrollment:
        # Enrollment is mandatory in order to exercise the restricted enrollment route.
        with sessions() as db:
            user = db.get(User, uid)
            user.two_factor_required = True
            db.commit()
        token, pending_id, secret = start_setup(sessions, uid)
    else:
        token, pending_id = challenge(sessions, uid)
    code = service._totp_code(secret, STEP)

    def mutate():
        with sessions() as db:
            user = lock_user(db, uid)
            if change == "reset":
                reset_user_two_factor(db, user)
            else:
                user.two_factor_required = True
                invalidate_security(db, user)
            db.commit()
        return 204, None

    results = contend(
        sessions,
        pg_engine,
        uid,
        [lambda: verify(sessions, token, code, enrollment=enrollment), mutate],
    )
    assert results[0][0] in {200, 401}
    assert results[1][0] == 204
    with sessions() as db:
        user = db.get(User, uid)
        assert user.two_factor_required is True
        assert user.security_generation >= 1
        assert db.get(PendingAuthentication, pending_id).consumed_at is not None
        for row in db.scalars(select(AuthSession).where(AuthSession.user_id == uid)):
            assert row.revoked_at is not None and row.security_generation < user.security_generation
        if change == "reset":
            assert user.two_factor_method is None
            assert service.authentication_action(db, user) == "two_factor_enrollment"
    if results[0][0] == 200:
        assert session_status(sessions, results[0][1]["access_token"]) == 401
    assert verify(sessions, token, code, enrollment=enrollment)[0] == 401


@pytest.mark.parametrize("credential", ["totp", "recovery", "enrollment"])
def test_session_insert_failure_rolls_back_security_consumption(
    sessions, pg_engine, account, credential
):
    uid, secret = account(enrolled=credential != "enrollment")
    if credential == "enrollment":
        token, pending_id, secret = start_setup(sessions, uid)
    else:
        token, pending_id = challenge(sessions, uid)
    if credential == "recovery":
        code = f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}"
        with sessions() as db:
            db.add(RecoveryCode(user_id=uid, code_hash=hash_token(code)))
            db.commit()
    else:
        code = service._totp_code(secret, STEP)

    def fail_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO AUTH_SESSIONS"):
            raise RuntimeError("Synthetic session insert failure")

    event.listen(pg_engine, "before_cursor_execute", fail_insert)
    try:
        with pytest.raises(RuntimeError, match="Synthetic session insert failure"):
            verify(sessions, token, code, enrollment=credential == "enrollment")
    finally:
        event.remove(pg_engine, "before_cursor_execute", fail_insert)
    with sessions() as db:
        assert db.get(PendingAuthentication, pending_id).consumed_at is None
        assert not db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()
        assert db.get(User, uid).security_generation == 0
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == uid))
        if credential == "enrollment":
            assert (
                enrollment.verified_at is None and enrollment.pending_secret_ciphertext is not None
            )
            assert not db.scalars(select(RecoveryCode).where(RecoveryCode.user_id == uid)).all()
        elif credential == "totp":
            assert enrollment.last_accepted_step == STEP - 1
        else:
            assert (
                db.scalar(select(RecoveryCode).where(RecoveryCode.user_id == uid)).used_at is None
            )
    assert verify(sessions, token, code, enrollment=credential == "enrollment")[0] == 200


@pytest.mark.parametrize("enrollment", [False, True])
def test_concurrent_attempt_exhaustion_is_bounded(sessions, pg_engine, account, enrollment):
    uid, _ = account(enrolled=not enrollment)
    if enrollment:
        token, pending_id, _ = start_setup(sessions, uid)
    else:
        token, pending_id = challenge(sessions, uid)
    results = contend(
        sessions,
        pg_engine,
        uid,
        [lambda: verify(sessions, token, "not-a-code", enrollment=enrollment)] * 8,
    )
    assert sorted(status for status, _ in results) == [400] * 5 + [429] * 3
    with sessions() as db:
        pending = db.get(PendingAuthentication, pending_id)
        assert pending.attempt_count == 5 and pending.consumed_at is None
        assert not db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()
        if enrollment:
            setup = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == uid))
            assert setup.pending_attempt_count == 5 and setup.verified_at is None


@pytest.mark.parametrize("change", ["reset", "policy"])
@pytest.mark.parametrize("first", ["verification", "security_change"])
def test_both_security_change_transaction_orders(sessions, pg_engine, account, change, first):
    uid, secret = account(required=change == "reset")
    token, pending_id = challenge(sessions, uid)
    code = service._totp_code(secret, STEP)
    payload = ChallengeVerifyRequest(pending_token=token, code=code)

    def verification(db):
        try:
            return 200, router.verify_challenge(payload, request(), db)["data"]
        except HTTPException as exc:
            db.rollback()
            return exc.status_code, None

    def security_change(db):
        user = lock_user(db, uid)
        if change == "reset":
            reset_user_two_factor(db, user)
        else:
            user.two_factor_required = True
            invalidate_security(db, user)
        db.commit()
        return 204, None

    before, after = (
        (verification, security_change)
        if first == "verification"
        else (security_change, verification)
    )

    def waiting_worker():
        with sessions() as db:
            return after(db)

    with sessions() as db, ThreadPoolExecutor(max_workers=1) as executor:
        lock_user(db, uid)
        future = executor.submit(waiting_worker)
        try:
            deadline = time.monotonic() + 10
            blocked = 0
            with pg_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
                while time.monotonic() < deadline:
                    blocked = observer.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                            "AND cardinality(pg_blocking_pids(pid)) > 0"
                        )
                    ).scalar_one()
                    if blocked:
                        break
                    time.sleep(0.02)
            assert blocked >= 1, "Second transaction must block before first transaction commits"
            result_before = before(db)
        finally:
            db.rollback()
        result_after = future.result(timeout=20)
    verification_result = result_before if first == "verification" else result_after
    assert verification_result[0] == (200 if first == "verification" else 401)
    with sessions() as db:
        user = db.get(User, uid)
        assert user.two_factor_required is True and user.security_generation == 1
        rows = db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()
        assert len(rows) == (1 if first == "verification" else 0)
        assert all(row.revoked_at is not None and row.security_generation == 0 for row in rows)
        assert db.get(PendingAuthentication, pending_id).consumed_at is not None
    if first == "verification":
        assert session_status(sessions, verification_result[1]["access_token"]) == 401


def test_password_session_racing_mandatory_policy(sessions, pg_engine, account):
    uid, _ = account(enrolled=False, required=False)

    def issue():
        with sessions() as db:
            try:
                token, _ = service.create_session(db, db.get(User, uid), None, None)
                return 200, token
            except HTTPException as exc:
                db.rollback()
                return exc.status_code, None

    def mandate():
        with sessions() as db:
            user = lock_user(db, uid)
            user.two_factor_required = True
            invalidate_security(db, user)
            db.commit()
            return 204, None

    results = contend(sessions, pg_engine, uid, [issue, mandate])
    assert results[0][0] in {200, 409}
    assert results[1][0] == 204
    with sessions() as db:
        user = db.get(User, uid)
        assert user.two_factor_required is True and user.security_generation == 1
        assert service.authentication_action(db, user) == "two_factor_enrollment"
        rows = db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()
        assert all(row.revoked_at is not None and row.security_generation == 0 for row in rows)
    if results[0][0] == 200:
        assert session_status(sessions, results[0][1]) == 401


def test_challenge_expiry_rechecked_after_lock_wait(sessions, pg_engine, account):
    uid, secret = account()
    token, pending_id = challenge(sessions, uid)
    with sessions() as db:
        db.get(PendingAuthentication, pending_id).expires_at = datetime.now(UTC) + timedelta(
            seconds=2
        )
        db.commit()
    results = contend(
        sessions,
        pg_engine,
        uid,
        [lambda: verify(sessions, token, service._totp_code(secret, STEP))] * 2,
        after_blocked=lambda: time.sleep(2.1),
    )
    assert [status for status, _ in results] == [401, 401]
    with sessions() as db:
        assert db.get(PendingAuthentication, pending_id).consumed_at is None
        assert not db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()


def test_pending_token_never_authorizes_application_session(sessions, account):
    uid, _ = account(enrolled=False)
    token, _ = challenge(sessions, uid, "two_factor_enrollment")
    assert session_status(sessions, token) == 401
    with sessions() as db:
        assert not db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()


def test_nonprivate_target_rejected_before_driver_connect(pg_conf):
    import psycopg

    with pytest.raises(RuntimeError, match="Driver target rejected"):
        psycopg.connect(
            host=pg_conf["socket"] + "/nonexistent-rejected-socket",
            port=pg_conf["port"],
            dbname=pg_conf["database"],
            user=pg_conf["role"],
        )


@pytest.mark.parametrize("target", ["port", "dbname", "user", "service", "conninfo"])
def test_unexpected_connection_identity_rejected_before_connect(pg_conf, target):
    import psycopg

    kwargs = {
        "host": pg_conf["socket"],
        "port": pg_conf["port"],
        "dbname": pg_conf["database"],
        "user": pg_conf["role"],
    }
    if target == "conninfo":
        kwargs["conninfo"] = "dbname=nonexistent_test_target"
    elif target == "port":
        kwargs[target] = pg_conf["port"] + 1
    else:
        kwargs[target] = "nonexistent_test_target"
    with pytest.raises(RuntimeError):
        psycopg.connect(**kwargs)


def test_explicit_dotenv_rejected_before_read(pg_conf):
    from app.core.config import Settings

    with pytest.raises(RuntimeError, match="Dotenv loading prohibited"):
        Settings(_env_file="nonexistent-disallowed-test.env")


@pytest.mark.parametrize("credential", ["totp", "recovery", "enrollment"])
def test_actual_database_session_failure_is_atomic(sessions, account, credential):
    uid, secret = account(enrolled=credential != "enrollment")
    if credential == "enrollment":
        token, pending_id, secret = start_setup(sessions, uid)
    else:
        token, pending_id = challenge(sessions, uid)
    if credential == "recovery":
        code = f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}"
        with sessions() as db:
            db.add(RecoveryCode(user_id=uid, code_hash=hash_token(code)))
            db.commit()
    else:
        code = service._totp_code(secret, STEP)
    missing_user = uuid.uuid4()

    def violate_session_foreign_key(db, context, instances):
        for row in db.new:
            if isinstance(row, AuthSession) and row.user_id == uid:
                row.user_id = missing_user

    event.listen(Session, "before_flush", violate_session_foreign_key)
    try:
        with pytest.raises(IntegrityError) as failure:
            verify(sessions, token, code, enrollment=credential == "enrollment")
        assert failure.value.orig.sqlstate == "23503"
    finally:
        event.remove(Session, "before_flush", violate_session_foreign_key)
    with sessions() as db:
        pending = db.get(PendingAuthentication, pending_id)
        assert pending.consumed_at is None and pending.attempt_count == 0
        assert not db.scalars(select(AuthSession).where(AuthSession.user_id == uid)).all()
        assert db.get(User, uid).security_generation == 0
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == uid))
        if credential == "enrollment":
            assert (
                enrollment.verified_at is None
                and enrollment.pending_authentication_id == pending_id
            )
            assert not db.scalars(select(RecoveryCode).where(RecoveryCode.user_id == uid)).all()
        elif credential == "totp":
            assert enrollment.last_accepted_step == STEP - 1
        else:
            assert (
                db.scalar(select(RecoveryCode).where(RecoveryCode.user_id == uid)).used_at is None
            )
    assert verify(sessions, token, code, enrollment=credential == "enrollment")[0] == 200
