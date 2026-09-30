# LingaaSys360 V2 API

The API is a modular FastAPI application with SQLAlchemy 2.x and Alembic. The
runtime database is PostgreSQL. Tests use isolated SQLite databases to validate
domain behavior without external services.

## Implemented API surface

All routes use the /api/v1 prefix. The current surface includes bootstrap,
primary login, pending password/TOTP/Email OTP challenges, sessions, TOTP
enrollment, organization branding/settings, encrypted SMTP configuration,
administrative users/roles/audit, department CRUD, device assignment,
productivity rules, department-scoped policy CRUD, search, and monitoring
summary contracts.

Successful JSON responses use a data envelope. Errors use a stable error
envelope with code, message, and optional details.

## Security boundary

Passwords use Argon2id. Session, pending-authentication, enrollment, and device
tokens are generated from the operating-system CSPRNG and stored only as
digests. TOTP and SMTP secrets are encrypted using the required local
LINGAASYS_SECRET_ENCRYPTION_KEY. Recovery codes and Email OTP codes are stored
only as digests.

FastAPI permission dependencies are authoritative. Administrative mutations
create audit records that exclude passwords, OTPs, encryption keys, SMTP
passwords, and session tokens. Email delivery can use authoritative server-managed `LINGAASYS_SMTP_*`
configuration when complete and valid. If server SMTP is absent or incomplete,
the API falls back to the database SMTP configuration, which stays disabled
until saved, tested successfully, and explicitly enabled.

## Commands

Run these from `apps/api` after activating the repository virtual environment:

```bash
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
../../.venv/bin/pytest tests
../../.venv/bin/ruff check app tests migrations
```
