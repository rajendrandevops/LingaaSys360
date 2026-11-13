"""Compare live local identities across an operator-controlled app restart; no writes."""

import hashlib
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from app.cli.rename_local_super_admin import (
    validate_database_identity,
    validate_local_settings,
)
from app.core.config import Settings
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session


def main():
    if os.name != "nt":
        raise RuntimeError("Windows local only")
    root = Path(__file__).resolve().parents[1]
    settings = Settings(_env_file=root / "apps/api/.env")
    validate_local_settings(settings)
    engine = create_engine(
        settings.database_url,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c default_transaction_read_only=on -c statement_timeout=5000",
        },
    )

    def snapshot():
        with Session(engine) as db:
            validate_database_identity(db)
            assert db.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
            signatures = {}
            for name, query in {
                "devices": "SELECT id,device_uid,agent_credential_hash FROM devices ORDER BY id",
                "departments": "SELECT id,name,code,status FROM departments ORDER BY id",
                "employees": "SELECT id,employee_code,department_id,status FROM employees ORDER BY id",
                "assignments": "SELECT id,device_id,employee_id,department_id,unassigned_at FROM device_assignments ORDER BY id",
                "accounts": "SELECT id,username,display_name,password_hash,is_super_admin FROM users ORDER BY id",
                "roles": "SELECT user_id,role_id FROM user_roles ORDER BY user_id,role_id",
                "role_grants": "SELECT role_id,permission_id FROM role_permissions ORDER BY role_id,permission_id",
            }.items():
                rows = db.execute(text(query)).all()
                signatures[name] = (
                    len(rows),
                    hashlib.sha256(repr(rows).encode()).digest(),
                )
            audit_count = db.execute(
                text("SELECT count(*) FROM audit_logs")
            ).scalar_one()
            latest = db.execute(
                text("SELECT max(last_seen_at) FROM devices")
            ).scalar_one()
            return signatures, audit_count, latest

    try:
        before, audit_before, receipt_before = snapshot()
        print(
            "Read-only checkpoint ready. Restart only the local application launcher, then enter VERIFY.",
            flush=True,
        )
        if input().strip() != "VERIFY":
            raise RuntimeError("Verification cancelled")
        verification_started = datetime.now(UTC)
        after, audit_after, _ = snapshot()
        assert before == after and audit_after >= audit_before
        print(
            "PASS: account/role, department/employee/assignment and device identity fingerprints preserved across app restart.",
            flush=True,
        )
        print(
            "PASS: device credential hashes unchanged; audit history retained.",
            flush=True,
        )
        deadline = time.monotonic() + 70
        while time.monotonic() < deadline:
            _, _, latest = snapshot()
            if (
                latest
                and receipt_before
                and latest > receipt_before
                and latest >= verification_started
            ):
                print(
                    "PASS: the existing agent sent a newer authenticated heartbeat after restart.",
                    flush=True,
                )
                return
            time.sleep(2)
        raise RuntimeError("No newer heartbeat observed within the verification window")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 -- never expose SQL parameters or identity fingerprints
        raise SystemExit(
            "Read-only restart check did not pass; sensitive details withheld. No records were changed by this checker."
        ) from None
