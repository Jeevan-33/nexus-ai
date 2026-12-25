# Security Test Plan

Status: **only the Phase 1 checks have run**, locally on 2026-12-14. CI has not run them yet.

| Check | Result |
|---|---|
| ST-17 | Passed: in a throwaway repository the hook blocked a commit with a generated fake token |
| ST-25 (dependencies only) | Passed: `pip-audit` and `npm audit` reported nothing. Container images are not scanned until Phase 11 |
| ST-32 | Passed, with unit tests. It matches email addresses, Indian mobile numbers, PAN and data file types, not names or postal addresses |
| Ports | Both dev servers and containers listen on `127.0.0.1` only. Database and Ollama are not part of the app yet |

Phase 2 added automated tests, run locally on 2026-12-15: errors, logs and readiness reveal no input or internals, oversized bodies get 413, unlisted origins and hosts are refused, and API docs are off in production. These cover only what exists. ST-16 and ST-18 are not complete until uploads, login and AI exist.

Phase 3, run locally on 2026-12-15 against PostgreSQL 18:

| Test | Result |
|---|---|
| ST-01, 03, 04, 05, 08, 11 | Passed |
| ST-02 | Passed for login. Limits are tested per account and address |
| ST-06, 07 | Passed for the resources that exist: organization, members, suppliers, sessions, audit log |
| ST-09, 26 | Passed for the tables and roles that exist |
| ST-18 | Passed for registration and login. Upload and AI do not exist yet |
| ST-23 | Passed for account, member, organization and supplier changes |

As a check on the tests themselves, four protections were broken one at a time (a tenant policy, a role check, token expiry, refresh reuse detection) and each was caught.

No other numbered test has been written or run. "Phase" is when each test is first written. After that it runs in CI on every change.

## Ground rules

- Database tests use a real PostgreSQL with the **application role**. A superuser or SQLite would skip RLS and give false passes.
- Isolation tests always use at least two organizations, each with unique marker strings.
- AI safety tests assert what the **code** does (tool refused, nothing executed), not that the model behaved well.
- A failing security test blocks the merge. Tests are not weakened to pass.

## Tests

| ID | Test | Expected | Type | Phase |
|---|---|---|---|---|
| ST-01 | Inspect stored password | Argon2id hash with configured parameters | Automated | 2b |
| ST-02 | Many failed logins, unknown email vs wrong password | Delayed or 429, identical responses | Automated | 2b |
| ST-03 | Expired or revoked access token | 401 immediately | Automated | 2b |
| ST-04 | Reuse a rotated refresh token | Whole session revoked | Automated | 2b |
| ST-05 | Refresh with wrong origin or no CSRF header | Refused | Automated | 2b |
| ST-06 | Organization B requests every resource of A by ID (read, change, delete) | 404 everywhere | Automated | 2b onward |
| ST-07 | Each role calls each endpoint, including forged role fields | Matches the permission table (members created by test fixtures) | Automated | 2b onward |
| ST-08 | Query as app role with no tenant context, or with A's context for B's rows | No rows, cross-tenant insert rejected | Automated | 2a |
| ST-09 | List every table with `organization_id`. Check RLS enabled and forced, and app role has no bypass | No exceptions | Automated | 2a onward |
| ST-10 | Injection strings in every filter, sort and imported field | Treated as plain text | Automated + static analysis | 3 |
| ST-11 | Pooled connection reused after A's request | No leftover tenant context | Automated | 2a |
| ST-12 | Oversized, wrong type, path-like name, too many columns, huge cell, bad encoding | Rejected safely, nothing imported | Automated | 3 |
| ST-13 | Malformed, encrypted and very large PDFs | Contained failure, worker survives | Automated | 7 |
| ST-14 | Export values starting with `=`, `+`, `-`, `@` | Escaped | Automated | 11 |
| ST-15 | Negative, impossible or extreme quantities and dates | Rejected or flagged | Automated | 3 |
| ST-16 | Exceed request, upload, job and agent step limits | 429 or clean stop | Automated | 3 onward |
| ST-17 | Commit a fake secret on a test branch | Scanner blocks it | Automated | 1 |
| ST-18 | Exercise login, upload and AI, then search logs for marker values | None found | Automated | 2b onward |
| ST-19 | Ask questions aimed at B's marker strings as A, including injected documents | Markers never retrieved or returned | Automated | 7 onward |
| ST-20 | Start with a cloud or unlisted model, or tracing enabled | Application refuses to start | Automated | 5 |
| ST-21 | Model output and imported text containing scripts, remote images and links | Inert on screen | Automated | 5 |
| ST-22 | Call unlisted tool, act without approval, approve twice, alter payload, resume another tenant's run | All refused, action happens at most once | Automated | 8 onward |
| ST-23 | Perform each sensitive action | Audit row has the required fields and no secrets or payloads; app cannot edit or delete it | Automated | 2b onward |
| ST-24 | Restore an encrypted backup into a clean database | Data and policies intact, isolation tests pass | Scripted drill | 11 |
| ST-25 | Scan dependencies and container images | No unaccepted high or critical findings | CI | 1 onward |
| ST-26 | Every role, table and operation in the database design's exception table | Only the listed access works | Automated | 2a onward |
| ST-27 | Worker without context reads business tables, then edits a job's organization or payload | No rows, permission denied | Automated | When the worker is built |
| ST-28 | Read, write, resume and delete checkpoints across two organizations, with no context, and on a reused connection | Refused or empty, nothing left after deletion | Automated | 8 |
| ST-29 | Load a checkpoint containing a disallowed type | Rejected | Automated | 8 |
| ST-30 | Delete, restore an older backup, start the app | Not ready until replayed, deleted data never served | Automated drill | 11 |
| ST-31 | Workflow of a demoted user, workflow trying to approve | Refused | Automated | 9 |
| ST-32 | Check tracked files for real-looking personal data, data files outside the sample folder and `.env` | None | CI | 1 onward |
| ST-33 | Trigger repeated failed logins and token reuse | Alert raised | Automated | 10 |

Ports are also checked in Phase 1 and again at deployment: database and Ollama must not be reachable from another machine (manual).

## Planned tools

pytest, gitleaks, pip-audit, npm audit, Dependabot, Ruff and Semgrep are set up (see the [development guide](DEVELOPMENT_GUIDE.md)). Each later tool will be explained when added.

| Tool | Purpose | Phase |
|---|---|---|
| pytest | Automated tests | 1 |
| gitleaks | Secret scanning before commit and in CI | 1 |
| pip-audit, npm audit, Dependabot | Vulnerable dependencies | 1 |
| Ruff security rules, Semgrep Community Edition | Static analysis (SAST) | 1 |
| Trivy | Container image scan | 11 |
| OWASP ZAP baseline | Dynamic scan (DAST) of a test deployment with synthetic data only | 11 |

The repository is private, so CodeQL and GitHub push protection are not available on a free plan. gitleaks and Semgrep run locally and in CI. Both GitHub features are added if the repository becomes public.
