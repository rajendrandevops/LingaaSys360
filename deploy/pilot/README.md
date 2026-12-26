# Phase 2P isolated Ubuntu pilot preparation

30 November 2026. **Not deployed; pilot approval and end-to-end acceptance are
blocked.** These files reuse the existing frontend, API, PostgreSQL and HTTPS
proxy. There is no new installer preview, collector or privileged activation.

## Approval and machine boundary

Supply the owner, unique Ubuntu host/storage identity, recovery point, approved
private DNS/IP, network rules and a separate disposable Windows endpoint. Approve
each deployment, fresh-cluster migration and Windows execution separately. No
current target is assumed. Never use staging 172.16.49.59, its subnet, secrets,
volumes or the enrolled workstation. Operator JSON is a safety record, not signed
authority. The host must be Ubuntu 24.04 with reviewed Docker/Compose supporting
`!override`, Python 3 and the reviewed cryptography package for secret generation.
No package installation is automated here.

Allocate 16 GiB RAM, 250 GB SSD and an independently recoverable host. The normal
service memory limits total 6.75 GiB; maintenance adds 2 GiB, qualification PG adds
3 GiB. Schedule qualification separately and measure actual pressure before ten
endpoints. No required Redis/Celery worker exists in the current implementation;
adding one would not create native ingestion.

Example disk budget, decimal GB: OS/images 40, PostgreSQL 25, backups 50,
logs/artifacts 5, future screenshots 50, unallocated headroom 80. A 250 GB disk is
about 232.8 GiB. `disk` reports a 25%/25 GB minimum free reserve; it does not stop
an unwired collector or install monitoring/scheduling. Alert delivery and automated
backpressure remain missing. Docker logs rotate at 10 MB x 3 per container; this
limits container logs, not PostgreSQL WAL or host journals.

## Prepare only on the approved fresh Ubuntu host

1. Copy the reviewed source through an approved channel. Create an operator-owned
   manifest from `lab.example.json`; replace every unapproved field and explicitly
   record approval. Set a unique lab ID, actual hostname, owner/recovery ID, private
   IP and unused private /24. Keep the exclusion of 172.16.48.0/21. Network owners
   must enforce isolation: Compose networks alone are not a host firewall.
2. Copy `pilot.example.env` to a protected lab-local file. Match all manifest
   values and replace the three unusable example image digests with reviewed
   locally built image digests. Reuse pinned base images from
   `../docker/base-images.env`. Building/transferring images is a separate action;
   no image has been built or pulled in this phase. Keep the env file non-secret.
3. Review/create `/srv/lingaasys360-pilot` as root-owned mode 0700. The helper
   requires existing protected parents and refuses an existing lab root. Verify
   the pinned PG image's secret-reader UID 999 and API UID 10001 first; rootless
   or remapped deployments need separate ownership qualification.
4. On that host only, run the following with protected non-secret file paths:

   ```sh
   python3 deploy/pilot/pilot_lab.py plan --manifest /approved/lab.json
   sudo python3 deploy/pilot/pilot_lab.py provision-secrets --manifest /approved/lab.json
   python3 deploy/pilot/pilot_lab.py check-env --manifest /approved/lab.json --env-file /approved/pilot.env
   ```

   Secret files are newly generated, exclusive mode 0600 in a 0700 directory.
   Existing roots/partial provisioning require review; never delete/reuse them
   automatically. Database credentials and a test-only receipt keypair are fresh.
   No private key is printed. The receipt key is not TLS, Authenticode, release
   approval, an enabled lifecycle policy or an implemented receipt producer.

5. Provision an independently issued trusted HTTPS certificate/key with the exact
   approved DNS SAN and chain. Place `tls_certificate.pem`, `tls_private_key.pem`
   and `smtp_ca_bundle.pem` in the secrets directory using reviewed ownership for
   UID 10001, not world-readable permissions. The CA bundle must be valid even
   though SMTP is disabled. Establish that CA trust in the disposable Windows
   LocalService and browser contexts. No self-trust flag, TLS bypass or operational
   certificate is supplied. Do not place credentials in argv/env/MSI properties.
6. Inspect rendered Compose before starting anything:

   ```sh
   docker compose --env-file deploy/docker/base-images.env --env-file /approved/pilot.env -f deploy/pilot/compose.yaml config --quiet
   ```

   Verify only the approved host IP exposes HTTP/HTTPS; neither PG has host ports.
   Application and qualification volumes are project-scoped and separate. The
   qualification service has an explicit profile. SMTP, WebAuthn and monitoring
   imports/foundation remain disabled. Release trust remains unprovisioned.

7. After separate deployment approval, the root-run local command is:

   ```sh
   sudo bash deploy/pilot/start-db.sh --approved-fresh-local-db /approved/lab.json /approved/pilot.env
   ```

   It ignores inherited Compose overrides, remote Docker context variables and
   stored client logins. It refuses existing project containers/volumes/networks and starts **only** a
   new DB, with no pull/build. Do not retry after partial startup without review.
   No script in this directory has been executed against Docker or a remote host.

## Schema and PostgreSQL qualification

The deployable entrypoint still requires **e6b4a92f7c31**. It must not be pointed at
f4/a2m/a2n and bypassed. Inspect a fresh pilot cluster identity using the existing
maintenance inspect command, then obtain explicit approval for that exact system
ID/fresh-volume migration using `../docker/backend/migrate.py` and its documented
fresh-empty procedure. Provision the existing separate migrator/runtime roles
with `../docker/provision.sql`; assign fresh role passwords using interactive
`psql \password`, never command arguments or SQL pasted into evidence. Do not
start API/frontend/proxy until schema/roles/TLS/health checks are qualified.

The `qualification` profile reserves a different database, secret, volume and
internal network for lifecycle migration tests. It is not started automatically.
Approve its container/volume/system_identifier and migration ancestry separately.
The existing `scripts/verify_mfa_postgres.py` needs its approved disposable-target
manifest and Linux PG18 binaries; Compose alone does not satisfy that runner.
Preserve e6/f4 guards. Run the existing four PG lifecycle/permit cases plus
claim/revoke/expiry, crash/restart persistence and restore checks there. **None has
run in Phase 2P.** SQLite tests are not PG concurrency or durability evidence.

## Backup, recovery and capacity

After approving the local pilot, `sudo bash deploy/pilot/backup-db.sh
--approved-local-backup /approved/lab.json /approved/pilot.env` takes a custom-format
dump over the DB container's Unix socket, with no password argument. It creates a
new mode-0600 file and SHA-256 sidecar, checks archive readability and preserves
failed `.partial` outputs. It does not certify a restore or encrypt the dump.
Use independently approved encrypted/off-host backup custody; never treat local
backups on the same SSD as disaster recovery.

Restore rehearsal is a separate approval on the fresh `qualification-db` only.
Record its container/volume IDs and `pg_control_system().system_identifier`;
verify it differs from the pilot. With the same explicit Compose files/env/project
as above and profile `qualification`, inspect the destination using:

```sh
# Prefix these with the reviewed docker compose invocation, on the approved host.
# Confirm zero user relations before restoring; do not drop an existing schema.
exec -T qualification-db psql -U ls360_qualification -d ls360_qualification -Atc "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'"
# Only after independent empty-target/system-ID approval:
exec -T qualification-db pg_restore -U ls360_qualification -d ls360_qualification --single-transaction --exit-on-error --no-owner --no-acl < /protected/approved-backup.dump
```

The fragments deliberately do not start a service or choose a target. Use the
protected backup's verified SHA-256 and qualified PG18 image. Check migration
revision, row counts/constraints and retained audit/device identities after
restore. Role grants, encryption-key recovery and application readback need
separate verification; `--no-owner --no-acl` is a data/schema rehearsal, not full
deployment restoration. No restore has run here. Snapshot rollback must reconcile
consumed grants/server history; never clear identity or blindly re-enroll.

Restore rehearsal requires another **fresh, separately approved** PG18 cluster
with recorded source/destination system IDs, empty database and isolated roles.
Verify backup SHA, archive listing and reviewed dump contents, then use
`pg_restore --exit-on-error --single-transaction --no-owner --no-acl` with that
fresh target's approved local connection. Do not use `--clean`, overwrite a live
database or point the restore at the pilot/staging. Reapply least-privilege grants,
compare row/identity/audit counts, reconnect API using its own secret and confirm
restart persistence. Restore is **not run**, and no destructive restore helper is
provided. Preserve device identity and consumed grants across guest rollback;
snapshot rollback is not backend authorization rollback.

The read-only `disk --manifest /approved/lab.json` command can supply JSON to an
approved local monitor; no cron/daemon is installed. Proposed screenshots: 300s
interval, compressed target 120 KiB, 8h/day, ten endpoints, seven-day retention
is approximately 0.769 GiB (960 images/day). Real size/load must be measured.
Capture is disabled. `screenshots-reserved` is only a protected reserved directory,
**not object storage, encryption, upload, a viewer or deletion implementation**.

## Windows and monitoring acceptance boundary

Use the Phase 2O DLL/MSI only as unsigned, unqualified evidence artifacts. Neither
is approved for a pilot endpoint. Complete signed broker/worker bootstrap,
protected policy provisioning, genuine service/backend receipt producers and
durable final completion before operational activation. Current source retains
all those refusal gates; this phase does not wire or enable them.

On an approved disposable Windows endpoint, follow the existing Phase 2H native
acceptance: LocalService ACL/DPAPI/CA, same UID/UUID authenticated service heartbeat,
exactly one Unassigned device, restart, outage, duplicate process and reboot.
Require actual backend evidence; SCM Running and console heartbeat are insufficient.
No existing endpoint credentials may be exported into the lab.

**The first monitoring vertical slice is not implemented.** The current observation
schema permits operator imports, not native locked/session events. A genuine
slice needs reviewed native WTS/session helper/IPC, device-authenticated ingestion,
PG schema/idempotency/assignment attribution and dashboard integration; none may
be replaced with synthetic observations. Screenshot, app/domain/USB collection,
retention/deletion and alerts remain separate subsequent work. Do not enroll ten
employees until one disclosed synthetic endpoint passes the real end-to-end gate.

Acceptance is blocked on target approval, reviewed images/TLS, isolated PG tests,
signed native integration and genuine collector evidence. No pilot or native
qualification is claimed by passing offline checks.
