# Local web quality sprint: 5 December 2026

This is an implementation batch within the requested 5–13 December sprint,
not a whole-application completion or production acceptance claim. Ubuntu pilot
and Windows installation work remain paused. Nothing is committed or published.

## Confirmed defects corrected

| Finding                                                          | Reproduction and correction                                                                                                                                                                                                                                                                                         | Severity         |
| ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------- |
| Employee search failure displayed old totals and pagination      | A real successful directory read followed by a synthetic 503 still displayed one matching employee for the failed query. Totals now say Unavailable and pagination is hidden until a successful read. Loading also no longer presents cached totals as current.                                                     | Medium           |
| Employee and Department retry lost keyboard focus                | Enter removed the focused retry button, leaving focus on the body. Both controls now use a shared button that focuses the stable main heading before requesting a retry.                                                                                                                                            | Medium           |
| Persisted device timestamps lost timezone information            | The actual localhost API serialized naive stored UTC timestamps without an offset. The strict UI showed Timestamp unavailable beside Online. Device and employee-device serializers now use the existing UTC normalization helper; null last-heartbeat values remain null. Client timezone validation is preserved. | Medium           |
| WebAuthn fixture could randomly violate the real password policy | One full API run failed bootstrap because random URL-safe password text can contain identity fragments such as MFA. The fixture now uses a hexadecimal alphabet, preserving 256 random bits and all production password/MFA requirements.                                                                           | Test reliability |

No new confirmed Critical/High web vulnerability was established in these samples.
The browser defects are not relabelled P0/P1 merely to satisfy a target count.

## Final executed checks

| Check                                                                     | Result                                                                                                   |
| ------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Full API suite on final runtime/test source                               | 982 passed; 14 existing HTTP422 deprecation warnings; zero isolation violations                          |
| Full frontend unit suite                                                  | 277 passed; no failures/skips                                                                            |
| Final real localhost browser matrix and workflows                         | 406 passed; zero page errors; 126 route/theme/width contexts and 58 native PNGs                          |
| Focused final timestamp/assignment/directory/employee/WebAuthn API checks | 45 passed                                                                                                |
| Jenkins release-safety static tests                                       | 4 passed; no Jenkins invocation                                                                          |
| TypeScript, ESLint, production Vite build                                 | Passed                                                                                                   |
| Ruff lint and API security rules                                          | Passed; no security-rule findings (not comprehensive SAST)                                               |
| Changed frontend/docs and new/test Python formatting                      | Passed                                                                                                   |
| Existing device-router whole-file formatting                              | Fails identically before/after: 23 formatter edit lines outside the change; deliberately not reformatted |
| Git whitespace                                                            | Passed                                                                                                   |

The initial combined API/scripts run remains red at the existing recovery-chain
gate described below. An intermediate API-only run had 980 passes and one fixture
bootstrap error before the WebAuthn password generator correction. The fresh
982-pass run supersedes it for API acceptance. Initial browser diagnostics include
missing browser-request headers, ambiguous labels, incorrect independent-read
endpoint assumptions and theme changes without a reload. These harness errors
were corrected to actual application contracts; they are not reported as product
vulnerabilities. No security assertion or authorization rule was weakened.

## Actual browser/API evidence

`apps/web/tests/verify_local_quality_sprint.py` runs a real Uvicorn HTTP listener
on 127.0.0.1:8017 against the existing API and test dependency overrides, with
fresh synthetic memory SQLite. A separate Vite 6.4.6 process on 127.0.0.1:5197
proxies API requests to it. Successful workflow responses are real server
responses. Only the two explicit failed-directory probes intercept 503s.

Authentication uses the real password challenge and a one-use synthetic MFA
recovery factor. The server sets an HttpOnly SameSite Strict cookie. Cookie Secure
is intentionally false in the existing test environment; deployed TLS/Secure-cookie
behavior is not certified. No authorization dependency is overridden.

The matrix visits every primary route plus Unassigned Devices at 390/768/1440px,
in light and dark themes. The harness asserts the actual rendered theme, document
width, one main heading and no nested interactive controls. Monitoring routes
exercise their honest unavailable states, not invented collector output.

Persisted UI workflows include department create/edit, employee create/edit/
deactivation, device assignment/unassignment and logout. Reload and independent
HTTP reads verify outcomes. The additional workflow cases cover stored-alert
acknowledgement, actual CSV export and organization settings. See the evidence
receipt for their final execution status; scenarios are not inferred from code.

Before evidence includes four failing directory assertions and a timezone-contract
failure. Native PNGs retain their original bytes and synthetic data only. Selected
phone/tablet/desktop captures were visually inspected. Automated captures do not
establish exhaustive visual, screen-reader or WCAG acceptance.

## Reproduce safely

Use the existing qualified dependencies; do not install or upgrade packages.
The shared development venv is older than the reviewed API crypto/image pins;
the executed API tests use the previously qualified external library overlay.
Create an external source workspace **excluding dotenv and operational state**,
with the reviewed existing frontend dependencies. In that workspace, extend the
existing Vite config with a loopback-only proxy to 127.0.0.1:8017 and port 5197.
The evidence folder retains the exact tested config and source hashes.

```text
node node_modules/vite/bin/vite.js --config dev.config.ts --host 127.0.0.1 --port 5197 --strictPort
.venv/Scripts/python.exe -B apps/web/tests/verify_local_quality_sprint.py --output <new-external-evidence-directory>
```

The second command runs from the repository with its qualified API environment.
The output path must be external and fresh. The test never loads deployment dotenv,
opens operational PostgreSQL, calls a remote host or imports Agent operations.
Its memory database disappears when the owned test API stops. This proves reload
persistence during the server process, not PostgreSQL restart durability.

Existing local commands remain `npm run typecheck`, `npm run lint`,
`npm run test:ui` and `npm run build`. `scripts/run_tests.py` selects fixture
suites only. Jenkins remains validation-only; no transfer/deployment is invoked.
Do not run broad formatting, npm install, npm audit fix or a live database check
as a substitute for these scoped gates.

## Security and dependency limits

The guarded API runs refuse operational database, network, installed Agent-state,
SCM and MSI mutation access. The actual browser runner is a separate loopback HTTP
integration test. API fixtures enforce memory SQLite; this is not PG qualification.

Ruff security rules were run against API source; their receipt is not comprehensive
SAST. Semgrep, Gitleaks, pip-audit and ZAP were unavailable in the checked command
environment; axe-core was absent from the qualified frontend dependencies. No tool
was installed. Basic browser accessibility assertions do not replace axe or speech
testing. No public npm/dependency advisory request was made: the earlier explicit
dependency-disclosure refusal remains in force. Vulnerability-free status is not
claimed. Existing lockfiles/manifests and shared environments are unchanged.

Qualified frontend versions observed locally: React/React DOM 19.3.0, Vite 6.4.6,
TypeScript 5.8.3, typescript-eslint 8.73.0, ESLint 9.39.5 and QRCode 1.5.4. API tests
assert the existing qualified cryptography 50.0.2/Pillow 13.0.0/pyOpenSSL 26.4.0
overlay. No dependency upgrade was required for these fixes.

## Final tree and responsibilities

| Path                                     | Responsibility and sprint boundary                                                                           |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `apps/web/src/App.tsx`, `navigation.ts`  | Authentication shell, page routing and permission-aware navigation; preserved                                |
| `apps/web/src/components/`               | Existing modules; Employee/Department failure handling corrected; shared `DirectoryRetryButton.tsx` added    |
| `apps/web/src/lib/`, `data/`             | API transport, session/generation handling, route/tab helpers and operational mapping; preserved             |
| `apps/web/tests/`                        | Existing units plus real localhost browser/API workflow runner; two VM loaders import the new real component |
| `apps/api/app/core/`, `domains/auth/`    | Settings, security, authorization, MFA, sessions and audit; preserved                                        |
| `apps/api/app/domains/devices/router.py` | Existing scoped device/employee routes; timestamp serialization corrected                                    |
| `apps/api/app/domains/`                  | Existing governance, policy, settings, monitoring and release/lifecycle domains; otherwise preserved         |
| `apps/api/tests/`                        | Timestamp contract regression and reliable WebAuthn fixture; existing security suites retained               |
| `apps/api/migrations/`, `models/`        | Database lineage/models; untouched                                                                           |
| `apps/agent/`                            | Native runtime/installer and qualification boundaries; paused and byte-preserved                             |
| `deploy/`                                | Docker/pilot configuration; paused and byte-preserved                                                        |
| `scripts/`, `Jenkinsfile`                | Existing local/CI validation and guarded recovery tooling; preserved                                         |

The evidence directory includes the complete non-ignored file tree and SHA-256
inventory, rather than representing this abbreviated responsibility map as every
file in the repository.

## Remaining work and GitHub readiness

**High readiness blocker, pre-existing:** the recovery contract explicitly pins
the reviewed chain through e6b4a92f7c31, while repository migrations now also include
f4/a2m/a2n. The combined API/scripts run reports 2 failed, 1055 passed and 93 errors;
the failures/errors are recovery graph refusals. No guard was weakened, migration
approved or schema applied to turn this gate green. A separate reviewed recovery/
schema qualification decision is required. This is not a newly established web
exploitation vulnerability.

**Open verification:** data-rich screenshot authorization/viewer flows, exhaustive
Manager/HR browser matrices, all auth/loading/race states, physical keyboard/speech,
other browser engines, deployed cookies/headers, scanner coverage and current
advisories. Existing API tests cover many authorization cases; they do not imply
all those browser scenarios were exercised. Real PG and native collector/service
acceptance remain outside this local sprint.

Recommended review groups: directory failure/focus fixes with their loader updates;
device timestamp contract/fix; WebAuthn fixture reliability; localhost integration
runner/evidence instructions. Review each sprint-only patch against verified
backups, since the same files contain earlier uncommitted work. Keep unrelated
pre-existing changes in separate reviews. A private integration branch is appropriate
after the blocked gates are resolved. No commit/push commands are prepared while
the complete quality gate is red; no Git write operation occurred.
