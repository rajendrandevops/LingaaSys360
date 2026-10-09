# Product hardening implementation checklist

This checklist records the verified starting point and the work for the local
hardening phase. It does not describe endpoint-agent or production deployment
work.

## Verified baseline

- [x] React, TypeScript and Vite build passes.
- [x] FastAPI lint and the existing nine tests pass.
- [x] PostgreSQL is at Alembic revision `d1192f926481`.
- [x] Departments, enrolled devices, device assignments and productivity rules
      already use authenticated PostgreSQL-backed APIs.
- [x] TOTP enrollment creates a real `otpauth` URI and verifies a current code.
- [x] Login enforces verified TOTP before creating an authenticated session.
- [x] TOTP secrets are protected at rest.
- [x] Branding, policies, administrative users and most settings are persisted
      by the server.
- [x] The full permission catalog is enforced by backend routes.

## Execution checklist

- [x] Stabilize the desktop sidebar and mobile drawer interaction.
- [x] Refine shared visual, accessibility, loading and empty-state patterns.
- [x] Improve the login experience and remove technical error wording.
- [x] Add server-persisted organization settings and validated branding assets.
- [x] Enforce password-change and second-factor states before session issuance.
- [x] Add TOTP reset and secret protection, plus recovery-code verification.
- [x] Add SMTP configuration and tested Email OTP challenge boundaries.
- [x] Add PostgreSQL-backed administrative user and role lifecycle APIs.
- [x] Expand the category catalog and department-aware rule inheritance/reset.
- [x] Add PostgreSQL-backed department-scoped policy lifecycle APIs.
- [x] Add monitoring aggregation contracts that return honest empty states.
- [x] Complete audit coverage for all administrative/security mutations.
- [x] Apply and verify Alembic migrations against local PostgreSQL.
- [x] Run frontend checks, backend lint/tests and real HTTP integration probes.

## Explicitly deferred

- Endpoint agents and telemetry collection
- Screenshot capture and Live View
- USB/application/domain collection
- Policy enforcement on endpoints
- Production/LAN deployment

## Root-account-only surfaces

- [x] USB Events is reachable only by the root Super Admin account. The
      `usb_events:*` catalog keys remain in the permission catalog for future
      policy evolution and are intentionally insufficient on their own.
      Frontend gating is `canViewPage()` in `apps/web/src/App.tsx`
      (sidebar and the page-level Access Restricted guard); the server-side
      contract for any future USB endpoint is `require_super_admin` in
      `apps/api/app/domains/auth/dependencies.py`, covered by
      `apps/api/tests/test_super_admin_only_surfaces.py`.
