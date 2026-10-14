import argparse
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.domains.auth.recovery import reset_user_two_factor
from app.models.entities import User


class RecoveryError(RuntimeError):
    """Raised when local operator recovery cannot be performed safely."""


def active_super_admins(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User).where(
                User.is_super_admin.is_(True),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        ).all()
    )


def reset_bootstrap_super_admin_two_factor(
    db: Session, *, expected_username: str | None = None
) -> User:
    super_admins = active_super_admins(db)
    if len(super_admins) != 1:
        raise RecoveryError(
            "Expected exactly one active Super Admin; recovery refused because the match is ambiguous."
        )
    user = super_admins[0]
    if expected_username and user.username != expected_username:
        raise RecoveryError("Active Super Admin username did not match the expected username.")
    reset_user_two_factor(
        db,
        user,
        audit_action="operator.super_admin_two_factor_reset",
        metadata={"reason": "local_operator_recovery", "username": user.username},
    )
    return user


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safely reset the single active bootstrap Super Admin 2FA state locally."
    )
    parser.add_argument(
        "--username",
        help="Expected Super Admin username. Recovery is refused if it does not match.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with SessionLocal() as db:
            with db.begin():
                user = reset_bootstrap_super_admin_two_factor(
                    db, expected_username=args.username
                )
        print(
            "Super Admin 2FA reset completed locally. "
            f"Username: {user.username}. The existing MFA requirement is preserved. "
            "Sign in and complete the account's required security steps."
        )
        return 0
    except RecoveryError as exc:
        print(f"Recovery refused: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
