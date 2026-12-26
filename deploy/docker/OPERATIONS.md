# Deployment operations - explicit operator scope

All examples are for a separately approved, identified deployment. None were run
against the staging server. Do not use these commands on the current Windows
development server, its normal PostgreSQL instance or historical test clusters.

Define a shell helper on Ubuntu only after reviewing the project/env files:

```bash
dc() {
  docker compose --env-file deploy/docker/base-images.env \
    --env-file deploy/docker/.env -f deploy/docker/compose.yaml "$@"
}
set -euo pipefail
```

Keep host backup paths outside the checkout, protected (`umask 077`) and freshly
reserved. Never overwrite an existing backup. App database content can include
encrypted MFA material, personal data, password/token hashes and recovery metadata.
Encrypt off-host copies using the approved backup system and access policy.

## Backup

1. Record Compose project, actual image refs/digests, PG system ID/version/revision,
   source/build manifest and published artifact manifest. Confirm the exact target.
2. Reserve a new directory in the approved backup location. Example (abort if it
   exists; select the real approved destination rather than reusing this literal):

   ```bash
   umask 077
   backup_dir=/APPROVED-BACKUPS/lingaasys360-UNIQUE-UTC-ATTEMPT
   mkdir -- "$backup_dir"
   dc exec -T db pg_dump -U ls360_bootstrap -d lingaasys360 \
     --format=custom --no-owner --no-acl > "$backup_dir/application.dump"
   sha256sum "$backup_dir/application.dump" > "$backup_dir/application.dump.sha256"
   dc exec -T db pg_restore --list < "$backup_dir/application.dump" \
     > "$backup_dir/archive-list.txt"
   ```

   Verify every command's exit status; on a dump failure retain/label the partial
   file and stop. Never retry into the same file or call it a verified backup.
   pg_dump uses a consistent logical snapshot; it is not a physical cluster image
   or PITR/WAL archive. It does not include database-role passwords. The bootstrap
   operation is a privileged local container action; do not expose its credential
   on a process command line or configure global trust/remote access to obtain it.

3. Back up the exact application encryption key through the approved secret vault,
   separately from the dump. Retain deployment/DB-role credentials and TLS material
   through their own protected process, not a plaintext tar in Git. Restoring a
   dump with a different encryption key can make existing MFA/SMTP data unreadable.
4. Preserve the read-only published agent artifacts and manifest as a coherent
   release. Coordinate with the external publisher; the application does not write
   these files. Branding/logo data is stored in PostgreSQL, not a writable image.
5. A successful hash/list is only archive validation. **Usability requires a restore
   drill** into a fresh, isolated target. No such PostgreSQL drill is claimed here.

For longer-term recovery objectives, design/test physical backups and WAL/PITR
separately. Do not infer them from these logical-dump commands.

## Restore drill / recovery

1. Obtain separate target-specific approval. Use a **new Compose project name and
   new data volume**, a reviewed env/secret set, no production proxy publishing and
   no shared external networks. Confirm it is empty and has a different system ID.
   Do not restore over the active volume and do not use `--clean` to force it.
2. Restore the approved application encryption key securely. New DB-role passwords
   may be provisioned for the new target, but the application encryption key must
   match the archive. Leave WebAuthn/monitoring/import rollout disabled.
3. Start only its new `db`, attest identity/empty catalog, run `provision.sql` and
   set its login passwords as in README. Do **not** run the initial migration tool
   before restoring a full application schema dump.
4. Verify the archive hash before streaming it. With `restore_dc` defined for that
   distinct reviewed project/env, restore transactionally:

   ```bash
   restore_dc exec -T db pg_restore -U ls360_bootstrap -d lingaasys360 \
     --role=ls360_migrator --no-owner --no-acl --single-transaction \
     --exit-on-error < "$backup_dir/application.dump"
   restore_dc exec -T db psql -v ON_ERROR_STOP=1 -U ls360_bootstrap \
     -d lingaasys360 < deploy/docker/grants.sql
   ```

5. Attest actual revision, object definitions, owners/ACLs, table counts/logical
   fingerprints and required constraints/indexes. The initial package accepts exact
   e6 only; a different revision remains blocked, never stamped/downgraded to fit.
   Verify runtime cannot create schema, write migration revision or become migrator.
6. Qualify restart/durability, encryption-dependent synthetic-account behavior and
   application recovery in isolation. Restored production credentials are not
   authorization to log in as a real user or enroll a new authenticator. WebAuthn
   credentials remain bound to the original RP; a different lab hostname cannot
   prove their actual login behavior. Use approved synthetic qualification data.
7. Retain the source archive, original deployment volume and all failed drill data.
   Traffic cutover or cleanup is a separate approved action. No destructive cleanup
   or automatic fallback is supplied by this package.

## Application update

1. Review/test the new source, immutable images and manifest on a disposable target.
   Scan vulnerabilities and record provenance/SBOM and actual registry digests.
2. Take/verify a protected backup and restore drill; retain old image refs and config.
   Confirm the new app supports the current DB schema and encryption key.
3. If a schema change is needed, stop: this initial tool only supports empty -> e6.
   Review a separate exact-source/target upgrade and its compatibility/rollback
   plan. Never add `alembic upgrade head` to startup, and never let a health probe
   repair a database. Upgrading the PostgreSQL major needs its own data migration.
4. During the approved maintenance window, stop application traffic/writers (for
   example `dc stop proxy backend frontend`), update only the protected release env
   image references and rerun release preflight. Keep the database volume and key.
5. Start the approved application services, qualify their health and real same-origin
   HTTPS authentication/authorization flow with synthetic data, then approve traffic.
   Docker health alone is not acceptance. On an uncertain result, stop and inspect;
   do not rotate secrets, migrate, reinstall or retry automatically.

## Rollback

- If no incompatible database change occurred, use the retained **exact prior image
  digests/config**, after verifying their schema compatibility, during a maintenance
  window. Preserve keys and volumes. Do not use moving tags or build old source on
  the server as an improvised rollback.
- If schema/data changed incompatibly, image rollback alone is insufficient. Restore
  a verified archive into a new isolated volume/project, validate it, and obtain
  explicit traffic-cutover approval. Reconcile writes since the backup under a
  reviewed recovery plan. No automatic downgrade or overwrite is allowed.
- Do not `docker compose down -v`, prune, delete volumes, erase failed attempts or
  change RP/origin/security flags to make an old release start.

## TLS, SMTP and credential maintenance

Renew TLS using the approved certificate workflow. Validate hostname, chain,
expiry and key match without exporting the private key. File-backed secret mounts
may retain an old inode after host-side atomic replacement: explicitly recreate
the proxy under approved scope and verify its public certificate; do not assume a
host file replacement or container liveness probe completed renewal.

Zimbra uses the existing server-managed SMTP configuration with authenticated
STARTTLS/TLS and CA/hostname verification. Rotate its dedicated password through
the approved Zimbra/secret-manager sequence and recreate the API when authorized.
The compose file adds no mail server and does not prove delivery. A restored
database-configured SMTP fallback also requires review before enabling egress.

Changing a PostgreSQL password file does not alter an existing role password.
Coordinate SQL role rotation and the protected file before restarting clients.
Application encryption-key rotation is a distinct data re-encryption/recovery
project; never replace it as routine password rotation. Docker and host administrators
can access mounted secrets/process memory; Compose is not a secret vault.

## Required Docker/Linux acceptance still pending

- Build/load all three images; run `nginx -t` with synthetic certificates and actual
  file ownership/read-only mounts, and verify local liveness probes.
- Verify same-origin API prefix/headers, secure cookies, CSRF/origin rejection,
  TLS chain/hostname and absence of host5432/8000 listeners.
- On fresh isolated PostgreSQL18, prove initial provisioning/migration, correct
  grants, e6 schema, application startup refusal before migration and successful
  startup after qualification. Test failure rollback and system-ID/source mismatch.
- Test dump/hash/list/restore/restart, data/key persistence, application update and
  compatible/incompatible rollback on disposable volumes.
- Check Zimbra DNS/firewall/certificate/submission with authorized recipients.
- Qualify actual staging CPU/architecture/storage, subnet collisions, firewall,
  certificate authority and host Docker behavior. The target172.16.49.59 has not
  been contacted. No installation, container lifecycle, real DB or delivery result
  should be inferred from local configuration/unit tests.

## Stabilization update and rollback

The 0.1.0-staging-ip.2 source changes no schema or secret values. Follow
[STABILIZATION.md](STABILIZATION.md) before updating any running service. A source
archive, draft EXE or green SQLite suite is not deployment approval. Client CA trust
changes require a separate managed rollout described in [CLIENT_TRUST.md](CLIENT_TRUST.md).
