# Phase 4D KiloCode handoff

Reviewed October 16, 2026 against the unchanged Phase 4C frontend and Phase 4B.1
contracts. Codex did not edit `apps/web/**`. Findings below require frontend-owned
changes and verification; no backend security workaround is needed.

## K4D-01 — new Live View request replays a terminal session

Priority: medium; resolve before accepting the session-request workflow for activation.

Files: `apps/web/src/components/monitoring/LiveView.tsx` (`requestId`, request form)
and its frontend tests.

Reproduced through real Chrome → FastAPI → disposable PostgreSQL:

1. Sign in to the isolated fixture using normal password/MFA.
2. Open Live View with an assigned fixture device and enter a purpose.
3. Request, approve and end the session.
4. Leave device and purpose unchanged; click **Request session** again.
5. The frontend reuses `requestId.current.id` because its key contains only device
   and purpose. The API correctly returns the original `ended` session; PostgreSQL
   contains no new request. The isolated harness records this as an observed finding,
   separately from the successful lifecycle checks.

Expected: distinguish an explicit **new request** from a retry. A deliberate new
request after `ended`, `expired`, `denied` or `failed` needs a new request UUID.
Network retries of the same pending/unknown-outcome submission must retain their
UUID. Do not generate a fresh UUID on every retry or change backend idempotency.
Do not silently edit the purpose to manufacture a new key.

Acceptance: termination and expiry followed by the same-device/same-purpose new
request create exactly one new session; double-clicks and network retries create
no duplicates. Fresh MFA, endpoint-consent limitations and five-minute expiry stay intact.

## K4D-02 — Activity/USB text-search controls have no searchable identity

Priority: medium usability/contract issue; scope and authorization remain intact.

Files: `apps/web/src/components/monitoring/shared.tsx` (`ScopeFilters`),
`apps/web/src/lib/api/monitoring.ts`, corresponding frontend tests.

The shared form renders **Search identity** for every module except screenshots.
The current backend contract permits an identity only for application/domain
observations. Activity and USB observations must have `identity=null`; the raw
directory's `q` is literal identity search. Therefore every nonblank text search
in those two modules filters out all valid observations. State, employee UUID,
device UUID, department and date filters work and were verified independently.

Reproduction with isolated fixtures: open populated Activity or USB Events; enter
any text in Search identity, apply filters, and observe an empty result. Clear
the query and the real records return. Backend validation intentionally forbids
adding application/domain identity or raw serial values to these event kinds.

Expected: hide the unsupported free-text search for these modules, or explicitly
mark it unavailable while keeping the supported filters. A broader event/employee
search requires a separately agreed backend contract. Do not invent query fields,
store serials or weaken data minimization.

Acceptance: meaningful supported filters remain; the interface offers no search
which cannot match any contract-valid record. App/domain identity search and
attendance Employee ID search remain functional.

## K4D-03 — ordinary fresh-auth guidance implies mandatory MFA

Priority: low, wording only.

File: `apps/web/src/lib/monitoring.ts` (`monitoringError`).

`fresh_authentication_required` is grouped with `fresh_mfa_required` and always
instructs the user to sign in with MFA. The server can legitimately require only
fresh password authentication for an ordinary account whose policy permits it;
Super Admin/sensitive MFA requirements remain mandatory.

Expected: preserve explicit MFA guidance for `fresh_mfa_required`; use policy-aware
"sign in again and complete the required verification" wording for ordinary
fresh-auth failures. Test both errors. No authentication logic or policy change.

## Confirmed contract limits

- Aggregate sorting is current-page only and is labeled accordingly. There is no
  server-sort parameter or device filter on the analytics endpoints.
- Read authorization is a session-bound POST grant carried in `X-Monitoring-Access`,
  never a URL token. GETs do not append audit records; authorization creation does.
- There is no Live View list endpoint, positive endpoint-consent transport or stream.
- Stored screenshots are not an available capture command.
- Migration/flags remain inactive live. Fixture success is not deployment approval.

Do not fix these findings by changing backend contracts, hiding security errors,
granting root access through ordinary permissions, or enabling monitoring live.
