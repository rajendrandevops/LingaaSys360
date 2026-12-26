# Docker packaging readiness

13 November 2026. **Packaging files implemented; Linux image/runtime and staging
deployment qualification remain pending.** No prebuilt application images were
produced or published because the local Docker engine is unavailable. The target
Ubuntu server172.16.49.59 was not contacted.

## Delivered implementation

- Three production-style Dockerfiles: multi-stage React/Vite build and non-root
  static server, hash-locked FastAPI runtime, and non-root HTTPS reverse proxy.
- Compose frontend/API/PostgreSQL/proxy with only80/443 published, private
  API/web/data networks, controlled SMTP egress, persistent PostgreSQL18 parent
  volume, read-only published agent-artifact mount and health checks.
- Immutable official base-image versions/manifests in `base-images.env`; exact
  Linux dependency wheel hashes in `backend/requirements.lock`; existing npm lock
  preserved. `.dockerignore` is deny-by-default and excludes dotenv, credentials,
  DB/backups, venv/node_modules, Windows agent builds and public ZIP archives.
- Runtime file-secret adapter: protected DB password/encryption/SMTP files are
  loaded only at container execution. No secret values are in Compose/Dockerfiles,
  build args or frontend assets. Host/Docker administrators still have privileged
  access; file-backed Compose secrets are not an encrypted vault.
- One runtime DB login with no DDL/role/database/RLS bypass rights; separate manual
  migrator and bootstrap roles. Ordinary API startup performs read-only exact-e6
  revision/privilege checks and **does not migrate/provision**.
- Explicit initial migration operation with approval, expected empty source,
  actual system ID, e6 target, injected connection, transaction/advisory reservation
  and timeouts. Provision/grant SQL is separately operator-invoked, never an initdb
  mount. It remains subject to real PostgreSQL qualification.
- Non-secret `.env.example`, prebuilt-image release validation, local-build-only
  tooling (no push/deploy), and deployment/backup/restore/update/rollback runbooks.
- Secure external Zimbra submission configuration with dedicated credentials,
  STARTTLS/TLS and CA/hostname verification; no SMTP container or delivery claim.

All existing authentication, MFA, WebAuthn guards, monitoring flags, schemas,
application/default-role permissions and Windows Agent code/packaging remain
unchanged. WebAuthn stays disabled by default and f4 is not automatically applied
or accepted. Image packaging creates no credential inventory, tamper protection,
collector, streaming or other missing functionality.

## Validation performed

| Check                                                        | Result                                                                              |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------- |
| Compose CLI                                                  | v5.6.1 available; engine unavailable, not started                                   |
| Engine-free rendered Compose + structural/security preflight | Passed;8 boundary checks                                                            |
| Default rendered deployment                                  | Four runtime services; maintenance excluded unless explicitly selected              |
| New packaging tests                                          | 18 passed,0 failed; no socket/DB/container operations in unit tests                 |
| Exact Linux dependency closure                               | 43 packages,51 active dependency edges verified for CPython3.12.16/Linux amd64      |
| Linux wheel downloads                                        | All43 downloaded with required hashes; independently rehashed; no host installation |
| Existing frontend unit suite                                 | 231 passed,0 failed/cancelled/skipped                                               |
| TypeScript                                                   | Passed                                                                              |
| External Vite production build                               | Passed with the same public ZIP/private-file exclusions as the image context        |
| New Python Ruff lint/format, syntax and Git whitespace       | Passed                                                                              |
| Proxy shell syntax                                           | Passed with existing Git Bash `-n`; script not executed                             |
| Docker build preflight without engine                        | Refused before build; no image or build manifest produced                           |

The host frontend build uses existing developer dependencies; it is not a Linux
`npm ci`/Docker image build. Dependency download/metadata checks are not an actual
Linux `pip install` or runtime test. Pure privilege/migration refusal tests do not
qualify PostgreSQL ACLs, catalogs, locks or transaction failure behavior.

The pinned bases resolved from public official-image metadata are Python3.12.16
slim-bookworm, Node22.23.5 bookworm-slim, Nginx1.30.6 alpine and PostgreSQL18.7
bookworm, all with immutable manifest digests. This freezes build inputs; it is
not a vulnerability-free or bit-identical-OCI-output certification. Scan and
qualify built images before publication. A Docker local image ID is not a registry
manifest digest. Example application refs remain deliberately invalid placeholders.

## Not yet verified / release blockers

1. A working approved Linux/amd64 Docker builder must build all three images,
   inspect their history/filesystem for excluded secrets and validate the actual
   non-root/read-only mounts and nginx config/TLS/Docker DNS behavior.
2. Supply a genuinely isolated PostgreSQL18 target. Qualify new roles, initial
   e6 chain/catalog, startup refusals, real permissions, migration rollback/identity
   failures, restart persistence, protected dump/restore and update/rollback.
   Normal PostgreSQL and historical clusters were not used as substitutes.
3. Supply real reviewed image refs/manifests, DNS, certificate chain/key, protected
   secret files and artifact directory. Run release preflight and approved live
   same-origin cookie/MFA/authorization/agent core smoke tests on disposable data.
4. Verify Zimbra TLS, account/sender permissions, firewall/DNS and delivery using
   authorized test recipients. Review database SMTP fallback on restores.
5. Qualify Ubuntu host architecture/storage/capacity, subnet collisions, firewall,
   Docker publishing and backup operations. No SSH, server configuration or staging
   deployment was performed. Actual application health/traffic acceptance is distinct
   from the supplied liveness probes.

Next step: use the reviewed build tool on an approved Linux Docker engine, followed
by a fresh isolated Compose/PG qualification. Publishing and staging deployment
require their own explicit operator action; neither is automated by the tools.

## Preservation and evidence

Only new packaging files were added. All440 pre-existing non-ignored files,
including all tracked/untracked UI/agent work, are SHA-256 identical to the baseline;
HEAD5918aa766495995164494d62b33fce1f5dd64a29 is unchanged. No original-file backup
was needed because no original was edited. Existing backups remain intact.

Detailed logs, source/addition hashes, immutable image metadata and dependency
verification are retained in the fresh external `LingaaSys360-Docker-Packaging-*`
evidence directory recorded by the task report. Initial new-check diagnostics
(maintenance-profile rendering, PowerShell UTF-16 output and a password-policy
boolean misclassified as a password) were corrected only in the new tooling; no
existing expectation or application security check was weakened.

No dependency was installed on the host. No Docker engine/service/database was
started, no image pushed, no production DB/migration touched, and no Git reset,
restore/clean/stash/commit/push or deployment occurred.

Start with [README.md](README.md), [OPERATIONS.md](OPERATIONS.md) and
[VALIDATION.md](VALIDATION.md). Official references used for packaging boundaries:
[Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/),
[pinned Docker build inputs](https://docs.docker.com/build/building/best-practices/),
[PostgreSQL image storage layout](https://hub.docker.com/_/postgres) and
[Nginx upstream DNS](https://nginx.org/en/docs/http/ngx_http_upstream_module.html#server).

## 14 November 2026 - explicit staging IP mode

A separately selected staging overlay now admits the exact configured private
HTTPS IPv4 origin only while WebAuthn is explicitly disabled. Production defaults
remain DNS-only. A matching, currently valid IP-SAN public certificate is required
before backend secret/database access. See [STAGING_IP_HTTPS.md](STAGING_IP_HTTPS.md).
This source change does not qualify real image execution, client trust, PostgreSQL
or an active staging deployment. Historical validation above remains historical;
current regression/build results are retained in the external Staging-IP-HTTPS report.

Current staging-IP regressions: 29 packaging tests, 105 guarded backend security
tests (including four new API cases), and 231 existing frontend tests pass.
Both production and staging engine-free Compose preflights and Ruff/Prettier pass.
The post-test local build request for `0.1.0-staging-ip.1` stopped before building:
the local Docker Desktop Linux engine pipe is absent. No updated images or build
manifest were produced; a running approved Linux Docker builder remains required.
No runtime HTTPS/client-trust or deployed staging success is claimed.

## 14 November 2026 - stabilization source release

Source release 0.1.0-staging-ip.2 corrects tmpfs option grouping, Nginx writable
paths and API/proxy address reservation. See [STABILIZATION.md](STABILIZATION.md)
and [CLIENT_TRUST.md](CLIENT_TRUST.md). These are tested source corrections; actual
Linux/container/PG/TLS/installer qualification remains a release gate. The source
bundle includes the approved unchanged infinity PNG and favicon wrapper; a signed
MSI and native deployment qualification remain unavailable.
