# LingaaSys360 Docker packaging

Deployment target: an **approved Ubuntu 24.04 / Linux amd64** host. The requested
staging address is **172.16.49.59**; no connection to that host is made by these
files or by the build/check tools. These files do not authorize deployment.

See [READINESS.md](READINESS.md) for completed checks and unverified release gates.

## What is packaged

| Service       | Purpose                                                       | Persistence / exposure                                                            |
| ------------- | ------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `proxy`       | Nginx TLS termination, HTTP redirect, same-origin API routing | Host ports **80/443 only**; externally supplied certificate/key                   |
| `frontend`    | Production Vite build served by non-root Nginx                | Internal `web` network; no host port, source mount or Vite dev server             |
| `backend`     | Existing FastAPI app, one Uvicorn worker, no reload           | Internal API/data networks; separate outbound SMTP network; runtime DB role only  |
| `db`          | Digest-pinned PostgreSQL 18                                   | Project-private named volume mounted at `/var/lib/postgresql`; no published port  |
| `maintenance` | Explicit inspect/initial migration operations                 | Disabled profile, no restart policy, migrator secret only; never ordinary startup |

The frontend builds with `/api/v1`, independent of the deployment hostname. The
proxy preserves that prefix, Host and the real browser Origin. It overwrites
forwarded headers and the API trusts only the proxy's fixed private IP. The pinned
Nginx resolves upstream container addresses through Docker DNS at runtime so
container recreation does not retain an obsolete address. Do not
replace that trust list with `*`. Review `API_NETWORK_CIDR` for host/VPN/LAN
conflicts before provisioning; the example subnet is not reserved on the server.

Only the proxy is externally published. `web`, `api` and `data` are internal
networks; the backend's dedicated `smtp_egress` network permits outbound Zimbra
submission. This is not an outbound-domain firewall: enforce approved SMTP egress
at the host/network boundary. No Docker socket, host networking or privileged
container is used. Do not attach existing application networks or database volumes.
This initial single-host package uses SCRAM on the private database bridge; it
does not configure PostgreSQL transport TLS inside that host. If policy requires
encrypted container-to-container database traffic or an external database, review
and qualify that TLS configuration separately rather than weakening authentication.

## Build inputs and image publication

`base-images.env` pins exact official-image tags **and manifest digests**.
The backend lock pins 43 packages plus compatible CPython 3.12/Linux amd64 wheel
hashes; no sdist compilation is allowed. The frontend uses the existing root npm
lock through `npm ci`. No host node_modules/venv, dotenv, backup, local DB, agent
build or public ZIP is in the allowlisted build context. No secret build args exist.

Build on an approved isolated Linux/amd64 builder with a working Docker engine
and Buildx. Do not build/publish an unreviewed dirty checkout. Current user work
is deliberately preserved; a Git commit alone does not describe its contents.

```bash
python3 deploy/docker/build_images.py \
  --registry REGISTRY/YOUR-NAMESPACE --version 0.1.0-staging.1 \
  --output /APPROVED-EXTERNAL-OUTPUT/build-0.1.0-staging.1.json
```

The tool checks the engine, builds/loads three **local** versioned images, records
HEAD, dirty status and a source/packaging fingerprint, and refuses a changed
fingerprint during the build. It does not log in, push, start Docker, SSH or
deploy. The fingerprint includes reviewed source/packaging, including local work;
it is not a clean-commit assertion. Immutable inputs give a repeatable recipe;
bit-identical OCI output and Linux image execution still require builder tests.

Before publication, run image vulnerability/SBOM review and the smoke matrix below.
Under separately approved registry publication, push each exact version and read
its **registry manifest digest** (for example with `docker buildx imagetools inspect`).
Record `REGISTRY/...:VERSION@sha256:ACTUAL-MANIFEST-DIGEST` in the release env file.
A local image ID is a config digest and **must not be substituted** for a registry
manifest digest. No app images have been built or published by this task.

Deployment Compose intentionally has **no `build:`**. `.env.example` contains
explicitly fake application digest references; replace them, not the pinned
official base references. Release validation rejects the placeholders. Retain
the previous image refs, base pins, source fingerprint and release env for rollback.

## Host and non-secret configuration preparation

1. Arrange separately approved Docker Engine/Compose installation for Ubuntu 24.04
   using [Docker's official Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/).
   This task does not install packages or start the engine on any host.
2. Supply an approved DNS hostname pointing to 172.16.49.59 and a browser/agent-trusted
   certificate whose SAN matches it. The IP is not a substitute WebAuthn RP ID.
   No ACME/certificate issuance or trust-store manipulation is automated.
3. Copy the reviewed deployment directory and release manifest to the host. Copy
   `.env.example` to a protected `.env` and replace hostname, prebuilt image refs,
   host paths and approved network/bind IP. Do not put passwords/keys in that file.
   Set `HTTPS_BIND_IP=172.16.49.59` if that exact interface is approved and present;
   otherwise review the all-interface example binding and firewall exposure.
4. Keep `WEBAUTHN_ENABLED=false` and `APPROVED_SCHEMA_REVISION=e6b4a92f7c31` for this
   initial packaging qualification. The current f4 source remains unqualified by
   authentication guards. Packaging does not enable monitoring, import, passkeys,
   credential CRUD, collectors, tamper protection or any other missing capability.
5. Review resource/storage capacity, time synchronization, DNS, firewall and Docker
   port publishing behavior. No capacity, connectivity or firewall check of the
   requested host has been performed.

Use the same command prefix consistently (shown from the repository/release root):

```bash
docker compose --env-file deploy/docker/base-images.env \
  --env-file deploy/docker/.env -f deploy/docker/compose.yaml config --quiet
python3 deploy/docker/check.py --env-file deploy/docker/.env --release
```

The check tool renders JSON **in memory**, with no engine required. It does not
print resolved config, read secret contents, test TLS, query a DB or authorize an
execution. Example mode is structural only. Do not archive raw resolved config
after adding secrets to custom configurations. File-backed Compose secrets are
bind mounts, not an encrypted vault; Docker/host administrators remain privileged.
[Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/).

## Protected runtime files

Create a new protected `SECRETS_DIR` outside the checkout, such as
`/etc/lingaasys360/secrets`. Reject an unexpected existing directory rather than
overwriting it. Provision through the approved secret manager; never echo secrets
into shell arguments/history, logs, images or Git. Use distinct random values.

| File                      | Content / host access for the initial rootful Linux deployment                                  |
| ------------------------- | ----------------------------------------------------------------------------------------------- |
| `postgres_admin_password` | Unique bootstrap password; root-owned mode0400                                                  |
| `db_migrator_password`    | Unique password of at least32 characters; UID10001 mode0400                                     |
| `db_runtime_password`     | Different password of at least32 characters; UID10001 mode0400                                  |
| `app_encryption_key`      | Strong Fernet-compatible key or exact existing key on restore; UID10001 mode0400                |
| `smtp_password`           | Dedicated Zimbra submission credential; UID10001 mode0400; empty only when SMTP is unconfigured |
| `smtp_ca_bundle.pem`      | Approved full public CA bundle, including any Zimbra private CA; readable by UID10001           |
| `tls_certificate.pem`     | Valid full-chain proxy certificate for APP_HOST; readable by UID10001                           |
| `tls_private_key.pem`     | Matching noninteractive TLS private key; UID10001 mode0400                                      |

The parent must permit container UID traversal without exposing private files;
root-owned mode0711 with private mode0400 files is one rootful-Linux arrangement.
Review UID10001 ownership and any rootless/user-namespace mapping before use;
do not make keys world-readable to fix a permission error. File-backed Compose
secret `uid/mode` overrides are not relied on; host ownership is authoritative.
All passwords allow a single final newline; leading/trailing spaces are preserved.

For a **fresh** deployment, an encryption key can be generated in an approved secret
manager, or from 32 random bytes encoded with URL-safe Base64. Do not generate a new
key during update/restore: encrypted TOTP, SMTP and other stored material require
the exact retained key. Back it up separately in the approved vault.

Create `AGENT_ARTIFACTS_DIR` as a dedicated persistent host directory, readable but
not writable by container UID10001 (for example root:10001, directory0750,
files0640). It may be empty; the existing UI then has no published agent download.
Only separately reviewed release binaries and their existing manifest go there.
No agent binaries or Windows source/build workflow were changed or built here.

## Controlled first database setup and migration

**These commands are future operator actions, not executed by this task.** Review
the exact Compose project, new volume, image digest, database identity and approval
before execution. Never reuse a historical cluster or normal PostgreSQL volume.

1. Inspect for name/volume/network collisions; do not adopt/repair an existing
   project silently. Start **only `db`**, not the whole stack. The official image
   initializes a new empty cluster and bootstrap database; it applies no application
   migrations. PostgreSQL18 uses the parent mount layout documented by the
   [official image](https://hub.docker.com/_/postgres).
2. In that new deployment, record `SELECT current_database(), current_user,
(pg_control_system()).system_identifier, current_setting('server_version_num');`
   as bootstrap. Confirm the intended new empty database and PostgreSQL18.
3. Run the reviewed `provision.sql` as bootstrap **only on this empty target**:

   ```bash
   docker compose --env-file deploy/docker/base-images.env --env-file deploy/docker/.env \
     -f deploy/docker/compose.yaml up -d db
   docker compose --env-file deploy/docker/base-images.env --env-file deploy/docker/.env \
     -f deploy/docker/compose.yaml exec -T db \
     psql -v ON_ERROR_STOP=1 -U ls360_bootstrap -d lingaasys360 < deploy/docker/provision.sql
   ```

   The example uses the configured default `lingaasys360`; if POSTGRES_DB differs,
   use that exact reviewed name in every psql/backup/restore command.
   The script creates separate non-superuser migrator/runtime roles, database/schema
   access and defaults. It grants only the migrator read access to
   `pg_control_system()` for system-ID attestation. These are PostgreSQL login roles,
   not application roles/default permissions.

4. Use interactive psql `\password ls360_migrator` and `\password ls360_runtime`
   to set the exact respective secret-manager values without command-line password
   arguments. Keep them synchronized with the protected files. Do not pass a secret
   through `-v`, shell interpolation or SQL text saved in history. No bootstrap
   credential is mounted into the runtime API or migration container.
5. Explicitly inspect the fixed target as migrator:

   ```bash
   docker compose --env-file deploy/docker/base-images.env --env-file deploy/docker/.env \
     -f deploy/docker/compose.yaml --profile maintenance run --rm --no-deps maintenance inspect
   ```

6. After separate migration approval and disposable PostgreSQL qualification:

   ```bash
   docker compose --env-file deploy/docker/base-images.env --env-file deploy/docker/.env \
     -f deploy/docker/compose.yaml --profile maintenance run --rm --no-deps maintenance \
     migrate --approve-execution --expected-current empty \
     --expected-system-id ACTUAL-REVIEWED-SYSTEM-ID --target e6b4a92f7c31
   ```

   The image-only Alembic environment requires an injected connection, never loads
   normal dotenv/app startup, rejects `head`/stamp/downgrade and targets the full
   existing chain to exact e6. It checks system ID, role, major version, exact empty
   source and an advisory reservation; rechecks after reservation; uses a transaction,
   lock timeout5s and statement timeout120s. No automatic retry or downgrade exists.
   A lost/failed result requires inspection, not another invocation. Commit/locking
   semantics remain unqualified until tested on the disposable PostgreSQL target.

7. Apply `grants.sql` explicitly via the same bootstrap psql command (correct exact
   database), then inspect/attest the result. Runtime DML is granted only on app
   tables/sequences; writing `alembic_version` is revoked. The runtime cannot create
   schema objects, become migrator, create roles/databases or bypass RLS. Inspect
   memberships and effective privileges; no extra cluster memberships are expected.
8. Start backend/frontend/proxy only after schema/permission qualification. Backend
   ordinary startup performs **read-only** revision/role checks; it runs neither
   provisioning nor migrations and refuses wrong/missing/unqualified schemas.
   First-account bootstrap follows the unchanged HTTPS/MFA application workflow;
   there are no seeded credentials in the images.

`POSTGRES_PASSWORD_FILE` initializes an empty cluster; changing that file does not
rotate the password of an existing cluster. All role/password rotation requires its
own reviewed SQL/secret update procedure. The initial migration runner deliberately
supports only empty -> e6; later schema upgrades need a separately reviewed exact
source/target procedure, not an automatic `upgrade head`.

## Secure Zimbra SMTP

No SMTP container is needed. Configure the existing application server-managed SMTP
with Zimbra's approved DNS submission hostname, normally587/STARTTLS (or465/implicit
TLS if enabled there), a dedicated authenticated sender account and matching
`SMTP_FROM_EMAIL`. Put its password only in the protected file. Set the public full
CA trust bundle, including an approved private CA where needed. The adapter requires
TLS/STARTTLS and verified CA/hostname behavior, and rejects incomplete authenticated
server-managed SMTP. It never disables certificate verification.

Zimbra account policy, sender permissions, relay restrictions, firewall/DNS and actual
delivery must be tested separately with approved recipients. No mail was sent here.
If server-managed SMTP fields are empty, the existing database-configured SMTP fallback
is unchanged; inspect restored configuration before allowing outbound mail. Do not
claim a secure, configured sender merely because the container starts. No protocol,
MFA email behavior or application notification permission was changed.

## Deployment acceptance before traffic

- Run example/release preflights, image scans and real Linux image smoke tests.
- Verify image digests, new volume identity, exact e6 catalog and least privileges.
- Validate certificate chain/SAN/expiry, HTTPS redirect, trusted proxy IP and exact
  Origin/CSRF behavior. Do not use `curl -k`, browser warning bypasses or wildcard trust.
- Check actual same-origin `/api/v1/health`, login/password/TOTP, required/root MFA,
  session invalidation, user/department authorization and controlled synthetic agent
  enrollment/heartbeat/status reads. Use only disposable users/devices initially.
- WebAuthn remains disabled. Its separate HTTPS/RP/schema/real-device approval remains
  necessary; packaging does not qualify f4, additive passkeys or physical phone pairing.
- Test Zimbra with an approved synthetic message and confirm no secret-bearing logs.
- Verify persistent DB restart and a backup/restore drill before considering release.

Container checks are intentionally distinct: pg_isready is server readiness;
`/api/v1/health` is existing API **liveness**, not a live DB/schema/feature certificate;
frontend/proxy health probes are local process checks, not public certificate checks.
The API's read-only schema/privilege gate runs at startup. Compose dependency health
conditions do not continuously certify the application, and an unhealthy status alone
does not automatically restart a container. The current in-process rate limiter is
not distributed; the package uses one API worker and makes no horizontal-scale claim.

## Operational runbooks and remaining qualification

See [OPERATIONS.md](OPERATIONS.md) for backup, restore, update and rollback. Retain
named volumes and all failed-attempt evidence. No prune/volume deletion/automatic
downgrade is supplied. Runtime data, keys, published artifacts and release manifests
must be protected and backed up with coordinated retention.

Linux Docker builds, nginx config/TLS execution, actual PostgreSQL provisioning/
migration/permissions, SMTP delivery, persistence/restart/restore and Ubuntu host
integration have **not** been certified without a working engine/isolated target.
The packaging files are executable candidates with local configuration/unit checks;
not prebuilt image binaries or an authorization to deploy to172.16.49.59.

## Explicit private-IP staging HTTPS

For HTTPS access at `https://172.16.49.59` with WebAuthn disabled, see
[STAGING_IP_HTTPS.md](STAGING_IP_HTTPS.md). The staging overlay is explicitly
opt-in; the base production deployment remains DNS-only.

## Stabilization source release 0.1.0-staging-ip.2

Use [STABILIZATION.md](STABILIZATION.md) for the reviewed update/rollback gates and
[CLIENT_TRUST.md](CLIENT_TRUST.md) for approved public-CA distribution. Every /tmp
mount is one quoted option string. The isolated API subnet reserves proxy .2 and
backend .3; forwarded-header trust remains limited to the proxy. Replace both IPs
and the subnet consistently if the approved staging network differs.
