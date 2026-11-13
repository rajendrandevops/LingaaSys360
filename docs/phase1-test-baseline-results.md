# Phase 1: Safe and trustworthy test baseline

Assessment: 10/11/2026, Asia/Kolkata.

**Result: the scoped local fixture baseline passes: 147 frontend tests and 700 Python tests.**
TypeScript, ESLint, Ruff, targeted formatting and Git whitespace checks pass.
This does not certify PostgreSQL integration, an installed Windows service, production deployment or Jenkins execution.

## Repository baseline and preservation

- Root: C:/Users/Admin/Documents/LingaaSys360.
- Branch: main.
- HEAD before and after: 2e63a3ba5f1982331e70466ad3692e353ac772bc.
- Initial status: 96 modified tracked files and 136 untracked status entries.
- Final status: 98 modified tracked files and 140 untracked status entries.
- Initial file-content snapshot: 382 tracked/untracked, non-ignored files.
- Phase changes: 12 existing files plus five new files listed below.
- The other 370 baseline files retain their original SHA-256 hashes.
- Pre-existing changes in phase-owned files were retained; phase-only diffs are saved externally.
- No source files were deleted. No dependency manifest versions or lockfile changed.

The external evidence directory is:

`C:\Users\Admin\AppData\Local\Temp\LingaaSys360-Phase1-20261110_150234`

It contains verified originals, backups.json, baseline-sha256.json, git-status-before.txt,
candidate-diffs-before.patch, phase1-only.patch, final-files.json, new-files.json,
preservation.json and complete reproduction/validation logs. Existing extra backup
of apps/web/tests/settings.test.mjs was verified but that file was not modified.
New files were absent in the initial snapshot; no original exists to back up.

## Exact files changed

### Tests and verification

- apps/agent/tests/test_entrypoint_routing.py: scoped routing fixture and 18 cases; forbidden native/runtime operations, real subclassable fake framework, correct binding patches, parser ordering and module/package restoration assertions.
- apps/api/tests/test_frontend_ui_contracts.py: reconcile four stale contracts with current shared routing, SMTP transport, capability disclosures and Employee 360 permission ownership. Add real isolated API assertions for disabled email OTP.
- scripts/tests/test_employee_schema_contract.py: verify one base/head, connected linear ancestry, employee-before-department ordering and the original identity migration contract.
- apps/web/tests/employee-profile.test.mjs: behavior test for section selection preserving employee, authoritative department and endpoint context.
- apps/web/tests/endpoint-security.test.mjs: verify agent viewers cannot issue enrollment authorizations for an employee without endpoints.
- apps/web/tests/email-transport.test.mjs (new): exercise metadata hydration, absence of stored credentials, read-only handler rejection and explicit delivery confirmation.
- scripts/tests/test_test_runner.py (new): verify deployment environment removal, fixed fixture-suite selection and failure exit propagation.
- apps/web/scripts/run-unit-tests.mjs (new): discover all *.test.mjs files explicitly without relying on shell wildcard support; propagate child failures.
- scripts/run_tests.py (new): use the existing virtual environment; sanitize deployment/test-selection environment; run only API, agent and tooling fixture suites.
- package.json: replace the incomplete UI filename list; add test:python and check:baseline.
- Jenkinsfile: expand only Python lint/fixture test stages. Existing setup, package, transfer and post stages are unchanged and were not executed.
- docs/phase1-test-baseline-results.md (new): this report.

### Import ordering and targeted test formatting

- apps/agent/src/lingaasys_agent/**main**.py.
- apps/api/app/domains/devices/router.py.
- apps/api/app/models/entities.py.
- apps/agent/tests/test_authorized_uninstall.py.
- apps/api/tests_windows_postgres/test_organization_persistence.py.

The three application files were compared with their backed-up originals using ASTs normalized only for imported-name ordering: all three match. No application statements, routing decisions, models, constraints or policies changed. The two import-cleanup test files also received targeted formatter changes. Their normalized ASTs match the originals apart from import ordering. The Windows PostgreSQL test was not executed.

## External backups and SHA-256 verification

Each existing changed file has an original at `<evidence>/originals/<repository-relative-path>`.
Every original hash below equals the corresponding backup hash. The full paths and both hashes are recorded in backups.json.

| Existing changed file                                            | Original SHA-256 = backup SHA-256                                |
| ---------------------------------------------------------------- | ---------------------------------------------------------------- |
| apps/agent/tests/test_entrypoint_routing.py                      | 4955c379aca4bb43e762055f28064e909073496a8573c5537ac4371366c8c916 |
| apps/api/tests/test_frontend_ui_contracts.py                     | dc8ece5d932e6228c0eada49b86a4f0d4b07a9f8d1f2ffd5474c0bda2e1166ae |
| scripts/tests/test_employee_schema_contract.py                   | c439324295f7acda8b3eb4f495eeed186924c061025a0e1152b356a406b68524 |
| package.json                                                     | aee4bef68cc3894dee8671b02d01fca3a58d03038671db8f3b29dc30b89f0900 |
| Jenkinsfile                                                      | 3240f7ca01d8966529552a1f7721bfeda9ca8a7a51e7193a4e614bc59f598e27 |
| apps/agent/src/lingaasys_agent/**main**.py                       | 541ac4285de8a5065ee058a752b05fabd3d4f76b5bb2e31de3f8044ee7430f1b |
| apps/agent/tests/test_authorized_uninstall.py                    | 27a28a164c942cf93e37d7523c578f7dac47ce5947488707fc884fcd656aa656 |
| apps/api/app/domains/devices/router.py                           | 1cba3068b2011aa033279fd1d254c6a60ea98fdc2a11ab3b8ea9564d3c6f7a10 |
| apps/api/app/models/entities.py                                  | bc1c9b7d372e64a68d35d32f2a034c6681d967606fd6a6cd25285e01e4f3e760 |
| apps/api/tests_windows_postgres/test_organization_persistence.py | 3fc6a502bb223f7c8c6818033d6547b409047cf413fd31d10911f64745d8a935 |
| apps/web/tests/employee-profile.test.mjs                         | d211141b45b4e382b78917ea5258e8655ec032f465c6e9dc689dc22a3f6a22d9 |
| apps/web/tests/endpoint-security.test.mjs                        | 19047a7de95383a8f1dcd249b26b90f8590f1c8c8fe99b2c2d69a1837ad95014 |

## Root cause of every original failure

All nine agent failures reproduced with an external import/runtime guard that blocked native SCM and endpoint-runtime escape. Reproduction: nine failed, two passed. The guard intentionally turns unsafe escaped calls into assertion failures; it does not establish native Windows behavior.

| Original failing test                                                      | Root cause                                                                                                                           |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| test_main_returns_zero_for_frozen_no_arg_scm_path                          | Mock modules were removed before main executed; ServiceFramework was not a reliable subclassable fake.                               |
| test_main_uses_parser_when_not_frozen                                      | Patched runtime.run_console after entrypoint had imported its own binding.                                                           |
| test_main_uses_parser_when_args_provided_even_if_frozen                    | Same incorrect patch location; the real console handler could run.                                                                   |
| test_frozen_detection_uses_getattr_fallback                                | Global flags placed after run; incorrect console patch and direct sys.frozen deletion also weakened isolation.                       |
| TestServiceEntryPointRouting.test_service_command_invokes_service_main     | Broad sys.modules deletion left stale parent-package references and patched a different service module from the import used by main. |
| TestServiceEntryPointRouting.test_service_command_propagates_runtime_error | Same inconsistent module state allowed the native service path instead of the intended mock.                                         |
| TestServiceEntryPointRouting.test_enroll_command_invokes_enroll_console    | Global options after the subcommand and patching the definition rather than entrypoint's binding.                                    |
| TestServiceEntryPointRouting.test_run_command_invokes_run_console          | Same argument ordering and incorrect patch binding.                                                                                  |
| TestServiceEntryPointRouting.test_uninstall_command_requires_administrator | Stale module references meant the administrator mock was not the function main imported.                                             |

The original frontend/tooling reproduction returned five failed and nine passed:

| Original failing test                                                                 | Evidence and reconciliation                                                                                                                                                                                                                                            |
| ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| test_employee_360_section_navigation_stays_employee_scoped_without_forced_scroll      | Local scopedEmployeeHash was replaced by employeeDetailHash/employeeModuleHash. Department context now prefers the persisted employee department. Preserve the identity, department, endpoint and no-forced-scroll assertions; add a navigation-handler behavior test. |
| test_settings_compact_sections_do_not_render_secret_configuration                     | Old CSS class and static backend-only email summary no longer exist. A permission-gated EmailTransportForm now supports metadata and write-only new credentials. Preserve secret protection through actual form behavior tests.                                        |
| test_settings_capabilities_do_not_claim_collection_or_deletion_is_operational         | Capability disclosure wording/layout changed; collection/deletion remain unavailable. Retain the limitation assertions and verify disabled email OTP against three real isolated API routes.                                                                           |
| test_mutation_controls_require_action_permissions                                     | Enrollment issuance moved from AdministrationPage to EmployeeDetail/EmployeeEndpointSecurity. Test the actual parent permission binding and child gates; add viewer denial behavior coverage.                                                                          |
| EmployeeSchemaContractTests.test_employee_migration_precedes_approved_department_head | An ancestry test incorrectly required the historical department revision to remain the latest head. Verify the graph and original ancestry instead of replacing it with a new hardcoded head.                                                                          |

No production routing defect was established by these failures. Phase 0 product/security gaps remain deferred.

## Migration graph review

Both commands completed without a database connection:

```text
.venv/Scripts/python.exe -B -m alembic -c apps/api/alembic.ini heads
.venv/Scripts/python.exe -B -m alembic -c apps/api/alembic.ini history --verbose
```

All twelve revision/down_revision pairs form one linear chain:

```text
d1192f926481 -> 7c4f8d9a21b3 -> a831e2d64f09 -> b62c1f0e947a
-> f1c4d9e7a201 -> 3e71c9d2a6b4 -> c82b4e916fa0 -> e53a7f4b2c19
-> 9a4e2c7d1b60 -> 4b7e91a0c2d3 -> c7f31a9b2e60 -> e6b4a92f7c31
```

No multiple heads or broken chain were found. No migration file changed.
The existing offline DDL test renders SQL only; no database migration was applied.

## Normal commands and CI coverage

```text
npm.cmd run test:ui
npm.cmd run test:python
npm.cmd run check:baseline
```

On other supported shells use npm in place of npm.cmd.

The previous UI command omitted five existing files: api-error-contract.test.mjs,
endpoint-security.test.mjs, monitoring.test.mjs, webauthn.test.mjs and
workspace-navigation.test.mjs. Discovery now selects all 18 test files, including
the new email transport tests.

The Python runner selects exactly apps/api/tests, apps/agent/tests and scripts/tests.
It removes inherited LINGAASYS__, PG_, DATABASE_URL, PYTEST_ADDOPTS and PYTEST_PLUGINS;
sets an in-memory SQLite test configuration and fixed import paths; and propagates
pytest's exit status. The API fixture's pre-connect guard rejects non-memory databases.
The runner accepts no suite-selection arguments.

Jenkins now calls the same fixture runner and includes agent/tooling lint. No PostgreSQL
or browser/lifecycle suites were added to default verification. Jenkins itself was not
triggered or validated on its host. The existing npm run check remains unchanged:
it includes repository-wide formatting and artifact build, unlike check:baseline.

## Validation results

| Command/check                                                                                                                          | Final result                                                                   |
| -------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| npm.cmd run check:baseline                                                                                                             | Exit 0: TypeScript and ESLint passed; 147 frontend and 700 Python tests passed |
| node --test apps/web/tests/employee-profile.test.mjs apps/web/tests/endpoint-security.test.mjs apps/web/tests/email-transport.test.mjs | 20 passed                                                                      |
| Focused pytest: entrypoint, frontend contract, employee schema and runner tests                                                        | 34 passed                                                                      |
| Focused agent entrypoint tests after final assertion strengthening                                                                     | 18 passed                                                                      |
| Service foundation + service v1 + entrypoint tests in that order                                                                       | 51 passed                                                                      |
| scripts/tests                                                                                                                          | 46 passed                                                                      |
| Ruff check --no-cache apps/api apps/agent scripts/tests scripts/run_tests.py                                                           | Passed                                                                         |
| Ruff format --check on all seven changed Python test/runner files                                                                      | Passed                                                                         |
| Targeted Prettier: package.json and four changed/new JS files                                                                          | Passed                                                                         |
| git diff --check                                                                                                                       | Passed                                                                         |
| Alembic heads/history                                                                                                                  | Passed; offline graph inspection only                                          |

The full Python run reports 14 existing Starlette/FastAPI deprecation warnings around
HTTP_422_UNPROCESSABLE_ENTITY. These are warnings, not hidden failures, and were not
suppressed in the full run. It completed in 220.81 seconds.

A final targeted check also found existing formatting drift in the two import-cleanup test files; only those test files were formatted and checked. Authorized-uninstall and routing tests then passed together: 22 passed.

During implementation, narrow checks caught explicit Node global imports missing in
new files, JSX whitespace in a new assertion, formatting, and pairwise-iteration lint.
Those were corrected before the final focused checks. Original failure logs and final
pytest summaries are retained externally.

## Remaining limits

- Repository-wide Prettier was not rerun: the audit established protected .local-recovery enumeration fails with EPERM. No permissions or protected contents were changed. Targeted success is not a global formatting pass.
- PostgreSQL concurrency, migration/restore integration, installed LocalService/DPAPI sharing, reboot, MSI install/repair/upgrade/uninstall and real browser E2E remain unverified here.
- Synthetic/native current-user DPAPI tests and mocked SCM tests do not establish an installed-service workflow.
- No package install/upgrade, frontend artifact build, agent/installer build, signing, Jenkins run, remote transfer or deployment occurred.
- No real database, employee/device record, endpoint configuration, MFA policy, RBAC policy or production API contract changed.
- No commit, push or forbidden Git reset/clean/checkout/restore/stash/switch operation occurred.

## Next phase

Recommend Phase 2: reconcile approved security/enrollment contracts, especially single-use
per-endpoint authorization, production session maximum lifetime and rate-limiting scope.
That requires explicit approval for the behavior/security-policy changes and any migration.
Phase 2 has not started.
