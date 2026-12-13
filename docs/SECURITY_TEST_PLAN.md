# Security Test Plan

Status: **no test has been written or run.** "Phase" is when each test is first written. After that it runs in CI on every change.

## Ground rules

- Database tests use a real PostgreSQL with the **application role**. A superuser or SQLite would skip RLS and give false passes.
- Isolation tests always use at least two organizations, each with unique marker strings.
- AI safety tests assert what the **code** does (tool refused, nothing executed), not that the model behaved well.
- A failing security test blocks the merge. Tests are not weakened to pass.

## Tests

| ID | Test | Expected | Type | Phase |
|---|---|---|---|---|
| ST-01 | Inspect stored password | Argon2id hash with configured parameters | Automated | 2 |
| ST-02 | Many failed logins, unknown email vs wrong password | Delayed or 429, identical responses | Automated | 2 |
| ST-03 | Expired or revoked access token | 401 immediately | Automated | 2 |
| ST-04 | Reuse a rotated refresh token | Whole session revoked | Automated | 2 |
| ST-05 | Refresh with wrong origin or no CSRF header | Refused | Automated | 2 |
| ST-06 | Organization B requests every resource of A by ID (read, change, delete) | 404 everywhere | Automated | 2 onward |
| ST-07 | Each role calls each endpoint, including forged role fields | Matches the permission table | Automated | 2 onward |
| ST-08 | Query as app role with no tenant context, or with A's context for B's rows | No rows, cross-tenant insert rejected | Automated | 2 |
| ST-09 | List every table with `organization_id`. Check RLS enabled and forced, and app role has no bypass | No exceptions | Automated | 2 |
| ST-10 | Injection strings in every filter, sort and imported field | Treated as plain text | Automated + static analysis | 3 |
| ST-11 | Pooled connection reused after A's request | No leftover tenant context | Automated | 2 |
| ST-12 | Oversized, wrong type, path-like name, too many columns, huge cell, bad encoding | Rejected safely, nothing imported | Automated | 3 |
| ST-13 | Malformed, encrypted and very large PDFs | Contained failure, worker survives | Automated | 7 |
| ST-14 | Export values starting with `=`, `+`, `-`, `@` | Escaped | Automated | 5 |
| ST-15 | Negative, impossible or extreme quantities and dates | Rejected or flagged | Automated | 3 |
| ST-16 | Exceed request, upload, job and agent step limits | 429 or clean stop | Automated | 3 onward |
| ST-17 | Commit a fake secret on a test branch | Scanner blocks it | Automated | 1 |
| ST-18 | Exercise login, upload and AI, then search logs for marker values | None found | Automated | 2 onward |
| ST-19 | Ask questions aimed at B's marker strings as A, including injected documents | Markers never retrieved or returned | Automated | 7, 8 |
| ST-20 | Start with a cloud or unlisted model, or tracing enabled | Application refuses to start | Automated | 5 |
| ST-21 | Model output and imported text containing scripts, remote images and links | Inert on screen | Automated | 5 |
| ST-22 | Call unlisted tool, act without approval, approve twice, alter payload, resume another tenant's run | All refused, action happens at most once | Automated | 8, 9 |
| ST-23 | Perform each sensitive action | Audit row exists, app cannot edit or delete it | Automated | 2 onward |
| ST-24 | Restore an encrypted backup into a clean database | Data and policies intact, isolation tests pass | Scripted drill | 11 |
| ST-25 | Scan dependencies and container images | No unaccepted high or critical findings | CI | 1 onward |

Ports are also checked in Phase 1 and again at deployment: database and Ollama must not be reachable from another machine (manual).

## Planned tools

Nothing is installed yet. Each will be explained when added.

| Tool | Purpose | Phase |
|---|---|---|
| pytest | Automated tests | 1 |
| gitleaks | Secret scanning before commit and in CI | 1 |
| pip-audit, npm audit, Dependabot | Vulnerable dependencies | 1 |
| Ruff security rules, CodeQL | Static analysis (SAST) | 1 |
| Trivy | Container image scan | 11 |
| OWASP ZAP baseline | Dynamic scan (DAST) of a test deployment with synthetic data only | 11 |

CodeQL and GitHub push protection are free for public repositories. While the repository is private, gitleaks is the main secret check.
