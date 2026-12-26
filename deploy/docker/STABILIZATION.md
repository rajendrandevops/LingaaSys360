# Stabilization source release 0.1.0-staging-ip.2

14 November 2026. Source/configuration corrections and isolated testing only.
The existing Ubuntu deployment, database volume, secrets and certificates have not
been connected to or altered. This source bundle is not production qualification.

## Reviewed issues and scope

| Severity          | Evidence                                                                            | Result                                                                                                                                                       |
| ----------------- | ----------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| High              | Flow-style tmpfs YAML treated each comma-separated option as a different mount      | All four application services use one quoted, bounded /tmp mount; preflight rejects the original defect                                                      |
| High              | Proxy omitted FastCGI/uWSGI/SCGI temporary paths, leaving read-only image defaults  | All temp paths, startup error log and prefix now use /tmp or stderr; runtime Linux evidence still required                                                   |
| High              | Proxy reserved .2 while backend API network address was dynamic                     | Explicit proxy .2/backend .3 reservations; preflight rejects collisions, gateway/network/broadcast/out-of-subnet addresses; proxy-only header trust retained |
| Medium            | Standalone agent/API integration test depended on API-suite settings initialization | Test supplies its own synthetic settings/key without changing assertions, production secrets or authentication                                               |
| Medium            | Approved user-supplied infinity PNG now verified, backed up and hash-pinned         | Sidebar/login/title use LingaaSys infinity; favicon embeds exact PNG; old assets retained without redraw                                                     |
| High release gate | No qualified signed MSI/WiX/signing environment or approved guest manifest          | External draft EXE only; no installer/service/reboot/uninstall qualification                                                                                 |
| High release gate | No isolated PostgreSQL/TLS target qualified here                                    | e6 exact gate retained; no f4 migration/allowlist change, SQL operation or restore claim                                                                     |

No application runtime authorization, database schema, monitoring calculation,
collector, WebAuthn/TOTP protocol, agent service identity or API path was changed.
The staging-IP overlay still requires exact HTTPS IP origin, disabled WebAuthn,
inactive RP sentinel and a valid matching IP SAN. Production remains DNS-only.

## Browser/API evidence and limits

The new verify_staging_workflows.py visits all 20 implemented application routes
with actual App/CSS, real FastAPI responses, synthetic authenticated accounts and
memory SQLite. It checks a visible page instead of a blank screen and a controlled
503/recovery path; Department create/edit/delete are verified against real in-memory
records. Existing agent-core, polling, shell and unit suites retain their contracts.
No fake successful HTTP response is used by the new route harness.

This does not exercise every button on every page, production cookies/TLS,
PostgreSQL grants/locks, physical devices, browser trust or live staging logs. A
passing build is not evidence of those behaviors. Unsupported data collection is
explicitly unavailable; no monitoring data or new collector was fabricated.

## Agent capability boundary

Enrollment/immutable UID, device credential authentication, receipt validation,
heartbeat backoff, credential rotation/recovery, duplicate prevention, assignment
joins and server-received online/offline snapshots exist. Tests use synthetic
credentials and in-process transports; the core browser verifies the same ID/UID
through Inventory and Employee 360. Heartbeats are not continuous reachability.

Source includes LocalService SCM authoring, DPAPI credential storage and strict TLS
validation/redirect refusal. A synthetic host DPAPI unit roundtrip is not a real
LocalService/account/reboot qualification. No existing device credential was read.
The standalone agent suite is also rerun with native DPAPI explicitly deselected.

No active/window/URL/idle collector, screenshot collector, USB collector, endpoint
attendance collector or durable monitoring-event queue is implemented in the
agent. queue_depth=0 is reported metadata, not proof of a durable queue. Stored
backend observation/import features are not endpoint collection. Signed update
execution and MSI-enforced authorized removal remain unavailable. The existing CLI
removal grant is not OS tamper protection or an MSI gate. Do not enable monitoring
on employees or advertise these missing features as complete.

The draft PyInstaller EXE is built externally with existing dependencies; no package
installation, signing, publication or install is implied. Its source version is
still 0.1.0; artifact hashes distinguish this draft from historical files. Choose a
reviewed release version before distribution. WiX sources have an unqualified
prototype family identifier; do not change/ship it without upgrade/identity review.

## Safe Ubuntu update instructions (not executed)

1. Retain the actual currently working deployed Compose overrides, image digests,
   project name, approved origin/network addresses and protected file ownership.
   Do not replace an existing release env with the example or print secret values.
   Obtain administrator approval for a maintenance window and the exact change.
2. Verify the new archive sidecar, extract into a fresh release directory, run
   verify_transfer.py and read TRANSFER-README.md. Build on an approved isolated
   Linux amd64 builder with existing Docker/Buildx/Python3/Bash:

   ```bash
   bash build_snapshot.sh lingaasys360 0.1.0-staging-ip.2
   ```

   This builds locally only; it does not push, start containers or migrate. Review
   actual non-root/read-only execution, nginx -t, temp directory ownership, image
   history and SBOM before approved publication. Replace example refs with real
   reviewed version+registry digests, never local image/config IDs.

3. In an approved Python environment (cryptography is required for the public
   certificate release check), run the staging preflight and Compose config check:

   ```bash
   python3 -B deploy/docker/check.py --release --staging-ip --env-file /APPROVED/EXTERNAL/release.env
   docker compose --env-file deploy/docker/base-images.env --env-file /APPROVED/EXTERNAL/release.env \
     -f deploy/docker/compose.yaml -f deploy/docker/compose.staging-ip.yaml config --quiet
   ```

   Choose BACKEND_API_IP and PROXY_API_IP consistently with the approved existing
   API subnet; check actual occupancy through an authorized operator. Default .3/.2
   are not an attestation of free staging addresses. Never broaden trusted proxies.
   If network recreation is necessary, stop and review a maintenance plan first.

4. Verify approved backups and restoration on disposable PostgreSQL, including the
   unchanged encryption key dependency and agent-artifact state. This source update
   requires no schema change. Never run head/stamp/downgrade or a migration to fix
   container startup. The e6 guard and all provisioning controls stay in force.
5. Only after explicit administrator approval and passing lab qualification, use
   the existing project/release invocation to recreate the three application
   services with --no-deps. Example pattern, to be completed by the operator:

   ```bash
   docker compose --project-name EXISTING_PROJECT --env-file deploy/docker/base-images.env \
     --env-file /APPROVED/EXTERNAL/release.env -f deploy/docker/compose.yaml \
     -f deploy/docker/compose.staging-ip.yaml up -d --no-deps backend frontend proxy
   ```

   Do not recreate db, delete/reuse volumes or regenerate secrets. Verify normal
   trusted HTTPS, liveness, sign-in/TOTP, CSRF refusal, authorized read/save actions
   and real agent enrollment/heartbeat on an approved test VM. Do not capture codes,
   passwords or private QR content. See CLIENT_TRUST.md; never bypass warnings.

6. Physical Windows install/reboot/reconnect/removal tests need an approved disposable
   VM/snapshot, controlled HTTPS lab and a qualified signed installer. No production
   employee machine is a substitute. Monitoring needs explicit authorized collector,
   access-control and retention qualification before activation.

## Rollback

Preserve newer work and use the recorded **actual working deployed configuration**
and image digests under the same explicit maintenance approval. Do not roll back
to known broken repository defaults or blindly reuse an old source archive.
Recreate only approved application services, preserving the current database and
secret/key files. Schema is unchanged; no downgrade or restore is automatic.
If data restoration is needed, use the separately approved disposable-restore and
cutover procedure in OPERATIONS.md. Never use down -v, prune, volume removal,
blanket certificate deletion, permission weakening or a Git history reset.

## Remaining completion prerequisites

- Working approved Linux builder/runtime, actual image/TLS/read-only tests.
- Disposable PostgreSQL e6/backup/restore/role/concurrency qualification.
- Approved Windows guest, WiX/signing/trust chain and native lifecycle testing.
- Explicit administrator approval for every real deployment, service installation
  or monitored employee workflow. No such operation runs automatically.

## Approved branding delivered

The user subsequently supplied the exact PNG. The original 2172x724 artwork is
used without modification; see [branding-infinity.md](../../docs/branding-infinity.md).
The shared wordmark, browser title and faithful favicon wrapper are updated.
No existing custom organization logo, technical identifier or old asset is deleted.

## Recorded qualification results

- Full isolated API/agent suite: 1005 passed, 14 existing deprecation warnings.
  Runtime backend/agent sources remain unchanged.
- Standalone agent suite after fixture isolation fix: 162 passed, 1 native DPAPI
  case explicitly deselected by name; post-brand API/frontend-contract subset: 17 passed.
- Frontend units: 236 passed (231 existing plus five artwork/component cases).
- Packaging: 34 tests; production and staging Compose preflights pass.
- Actual Vite production bundle: 24 route/error/Department-mutation checks passed
  against real ASGI/memory persistence; 60 successful real API responses.
- Matching branding matrices: 18 original and 18 current light/dark/viewport contexts.
- Existing core browser: 7 actual agent/API/React groups; MFA: 154 checks; shared
  shell: 331 checks across 54 contexts; polling/cancellation: 29 checks.
- TypeScript, ESLint, Ruff/format, Prettier, host Vite build and whitespace pass.

Counts overlap; browser assertions are not additional collected unit tests. The
initial full-suite node-specific DPAPI deselection used the wrong collection root,
so one synthetic temporary-value DPAPI roundtrip did run on the build host. This
is not LocalService/installed-agent qualification and accessed no real credential.
The separate final agent run uses a name filter and excludes that native case.
No native SCM/install/reboot/uninstall test or production SQL operation occurred.
