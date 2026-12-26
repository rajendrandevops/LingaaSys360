# Sunday sprint Phase 2: dependency hardening

15 November 2026. Dependency source/lock updates qualified in an isolated copy and
Python library overlay. No deployed service, shared development environment,
Agent build tool, database, rollout flag or authorization behavior was changed.

## Version changes

| Package           | Before | Qualified version | Reason                                                                                   |
| ----------------- | ------ | ----------------- | ---------------------------------------------------------------------------------------- |
| Vite              | 6.4.3  | 6.4.5             | Stable patched 6.x; 6.4.4 still matched another advisory                                 |
| source-map-js     | 1.2.1  | 1.2.2             | Indexed source-map denial-of-service fix; transitive lock update                         |
| cryptography      | 45.0.7 | 50.0.2            | Covers reviewed crypto/wheel advisories; latest patch on the minimum fully patched major |
| pyOpenSSL         | 25.3.0 | 26.4.0            | Patched callbacks and first release accepting cryptography 50.x                          |
| Pillow            | 12.3.0 | 13.0.0            | No patched stable 12.x release available for the reviewed advisories                     |
| dnspython         | 2.9.0  | 2.9.2             | 2.9.1 remained affected by the resource-use advisory                                     |
| opentelemetry-api | 1.45.1 | 1.45.2            | Traceparent parsing denial-of-service fix                                                |

Python, Node, React, WebAuthn 2.6.0, ReportLab and the other Linux lock versions
are unchanged. API dependency floors explicitly prevent selecting older affected
versions. Linux wheel hashes cover exactly 43 packages; five version/hash blocks
changed. The npm lock has exactly two package-version changes. No forced override,
automatic audit fix, downgrade or prerelease was used.

## Remaining advisories and applicability

The npm lock re-audit reports seven moderate affected dependency entries, down
from nine entries including two high. They all concern the development-only
typescript-eslint/minimatch chain. Stable typescript-eslint 8.72.2 still declares
an affected minimatch branch (`^10.2.2`); the current parser uses 9.x, whose stable
releases end at affected 9.0.9.
Updating the parser chain alone would not fix it. A forced 9-to-11 override would
violate the declared range; no supported compatibility contract was established.
Keep the existing 8.46.0 chain until a stable supported fix or separately reviewed
migration is available. Do not downgrade to npm's suggested older parser version.

Vite/editor and source-map processing execute in development/build tooling, not
the static nginx runtime. ESLint consumes trusted project glob configuration;
remote application requests do not execute it. This limits demonstrated exposure
but does not erase the remaining advisory. The production-only npm query reports
no matches; it is not a zero-vulnerability guarantee.

All 43 updated Linux lock versions returned no OSV matches at verification time.
Prior GHSA/PYSEC records overlap. Package version matches do not establish every
exploit's reachability. App crypto paths use Fernet, P-256 and WebAuthn X.509 chain
handling; no app PKCS7 decryption/SECT-curve path was found. pyOpenSSL is used by
WebAuthn certificate-chain validation, not the application's SMTP SSL context.
SMTP uses Python's verified default SSL context. Pillow is used in private-image
sanitization/reads and ReportLab image processing. No endpoint collector exists
or was enabled. No adversarial test touched real credentials or services.

## Compatibility evidence

- Full existing API suite: 859 passed; 14 existing HTTP422 deprecation warnings;
  zero isolation violations. This covers auth/MFA/WebAuthn, session and scope,
  encryption/SMTP TLS, image processing and PDF contracts in memory.
- Real Chrome virtual-authenticator plus actual FastAPI verification: five groups
  passed. This is transient SQLite and intercepted HTTPS, not physical devices,
  real TLS transport, production cookies or PostgreSQL qualification.
- Synthetic cross-version probe: old 45.0.7 Fernet data decrypts under 50.0.2;
  wrong keys fail; old PKCS8 P-256 keys/signatures verify; PNG/JPEG/WEBP work under
  Pillow 13.0.0. No real encryption key or stored secret was used.
- Existing frontend: 236 units; TypeScript, ESLint and formatting pass. Existing
  Settings browser 374 checks, MFA enrollment 154 and Reports 222 pass.
- Actual Vite 6.4.5 production assets pass intercepted desktop/light and phone/dark
  navigation smoke. Production build succeeds externally. No server was started.
- Packaging tests: 34 pass with updated crypto and existing non-secret rendered
  fixtures; no engine/container/database operation. Linux wheels independently
  rehashed and all target marker/extra/version dependencies verified. Actual Linux
  installation/image runtime remains unqualified.

Backend Ruff lint passes. Its broad format check reports 17 pre-existing unchanged
Python files requiring formatting; no formatter was applied to those files. This
baseline limitation is retained separately from dependency compatibility results.

## Environment and reproducibility

The shared repository `.venv` and `node_modules` were deliberately not replaced:
they may support the enrolled development machine and existing developer processes.
They still contain their old dependency versions. The source/locks are fixed;
these existing environments are **not** remediated or certified by this phase.

Qualification used a new external source workspace with clean `npm ci`, plus
five hash-verified wheels in an external Python overlay and a built API wheel
carrying the updated metadata. `npm ls` and overlay `pip check` pass. Build tools
needed for the declared API wheel were confined to pip's temporary build isolation;
no shared Python, .NET, WiX, PyInstaller or pywin32 update occurred.

Before runtime use, provision a separately reviewed clean API/frontend environment
from these manifests and exact locks. Do not reuse the shared Agent build venv,
restart an existing service or treat the temporary overlay as a deployed runtime.
No Linux image was built or updated here. No secret rotation, migration or cipher
conversion is required or authorized by these dependency changes.

## Account-administration policy decision remains open

No RBAC code changed. Current `users:view` allows global non-root account listing,
search/count and metadata visibility across departments. Workforce department scope
is a separate contract. Root accounts retain their protected management paths;
non-root sensitive mutations need existing permissions, approved authority and
recent-authentication checks. An ordinary Department Manager does not gain user
administration from department data access.

Existing tests deliberately preserve global reads and creation without department/
delegation input. Other tests deny Auditor mutations, privileged-peer/root edits,
stale/revoked sessions, invalid grants and unauthorized role/security changes.

The organization must decide whether account directories are global to each
administrative role; if not, define immutable administrative read scope distinct
from workforce scope. Also define who may create accounts for which departments,
how an initial scope is assigned, and the separate authority to assign roles or
recover MFA. Do not silently inherit authority from data scope, activate draft f4,
or introduce restrictions/schema without that approved contract.

## Recovery and phase boundary

Four existing dependency files were backed up and SHA-256-verified before edits.
The task report records exact backup/current hashes and a task-only patch. Rollback
must compare each current file to the recorded post-change hash and restore only
the corresponding verified pre-change bytes, after explicit rollback instruction.
Stop on any subsequent edit; never reset/restore the working tree or other phases.
External qualification environments need no shared-environment rollback.

Phase 3's malformed-logo fix and all Agent/installer, schema, rollout, staging and
deployment work remain unstarted. Stop after Phase 2.

References: [cryptography changes](https://cryptography.io/en/latest/changelog/),
[Pillow 13 changes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html),
[pyOpenSSL changes](https://www.pyopenssl.org/en/latest/changelog.html).
