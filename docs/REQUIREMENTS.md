# Requirements

Priority: **MVP** (first usable release, phases 1 to 6), **V1** (portfolio release), **Later**.

Target customer: small and medium-sized **retail** businesses. Distribution businesses are a future expansion.

## Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | Register, log in, log out, see and revoke sessions. Each user belongs to an organization | MVP |
| FR-2 | Upload sales and inventory CSV files | MVP |
| FR-3 | Preview a file, map its columns, validate rows, report errors by row number | MVP |
| FR-4 | List and delete datasets (deleting removes their rows) | MVP |
| FR-5 | Dashboard: revenue over time, units sold, top and slow products, current stock | MVP |
| FR-6 | Generate a business report for a date range, with a written summary | MVP |
| FR-7 | Forecast demand per product and show accuracy against a simple baseline | MVP |
| FR-8 | Suggest reorders from forecast, stock on hand and supplier lead time | MVP |
| FR-9 | Manage suppliers and link them to products | MVP |
| FR-10 | Roles (Admin, Analyst, Viewer) enforced by the backend | MVP |
| FR-11 | MFA for Admins and Analysts, audit log | MVP |
| FR-12 | Upload documents (PDF, TXT, Markdown) and ask questions with citations | V1 (Phase 7) |
| FR-13 | Multi-agent assistant: a coordinator and specialist agents using approved tools | V1 (Phase 8) |
| FR-14 | Human approval before an agent performs a sensitive action | V1 (Phase 8) |
| FR-15 | Workflows: scheduled or rule-triggered tasks (for example low-stock check) | V1 (Phase 9) |
| FR-16 | AI monitoring: latency, errors, tool calls, user feedback, evaluation scores | V1 (Phase 10) |
| FR-17 | Add and manage team members | V1 (Phase 11) |
| FR-18 | Delete an organization and its data, export its data | V1 (Phase 11) |
| FR-19 | Excel upload, PDF report export | Later |
| FR-20 | Integrations (Shopify, Tally, email, supplier ordering), distribution features | Later |
| FR-21 | Billing, subscription plans, mobile app | Later |

## Regional and data format rules

| Topic | Rule |
|---|---|
| Market | India first. Country, currency, timezone, locale and date format are organization settings, but only Indian values are accepted for now |
| Currency | INR only. Stored as `NUMERIC`, never floating point |
| Display | `₹1,25,000.00` (Indian digit grouping), dates `DD/MM/YYYY` |
| Business timezone | `Asia/Kolkata`. "Today" and daily totals follow it |
| Database | Calendar dates as `date`, moments as `timestamptz` (UTC) |
| API | ISO 8601 (`2026-12-13`, `2026-12-13T05:30:00Z`). Money as decimal strings (`"125000.00"`) |
| Imported files | `DD/MM/YYYY` by default. Times without an offset are read as Asia/Kolkata |

## Non-functional requirements

These are **targets**. Nothing has been built or measured yet.

### Security and privacy (non-negotiable)

| ID | Requirement |
|---|---|
| SR-1 | Organization is derived by the server and enforced by services **and** PostgreSQL Row-Level Security |
| SR-2 | Authorization denies by default and fails closed |
| SR-3 | Argon2id passwords, short-lived access tokens, rotating revocable refresh tokens |
| SR-4 | Role-based access control, MFA for privileged accounts, rate limiting |
| SR-5 | TLS in production, encryption at rest, encrypted and restore-tested backups |
| SR-6 | No secrets or real data in Git. Secret scanning |
| SR-7 | No passwords, tokens, prompts or raw documents in logs |
| SR-8 | Agent tools authorize independently of the LLM. Sensitive actions need human approval |
| SR-9 | Business data does not leave our infrastructure without explicit authorization and a verified agreement |
| SR-10 | Audit log of security-relevant actions, defined retention and deletion |

Details: [security architecture](SECURITY_ARCHITECTURE.md). Proof: [test plan](SECURITY_TEST_PLAN.md).

### Performance (on the development laptop)
| Operation | Target |
|---|---|
| Typical API request | p95 under 300 ms |
| Dashboard query over 500,000 sales rows, with RLS on | p95 under 1 s |
| Import of 100,000 rows (10 MB limit) | under 60 s |
| LLM answer | under 30 s, with a visible progress state |

"p95" means 95% of requests are at least this fast. Password hashing is deliberately slow and is excluded from the API target.

### Scalability
- MVP scale: tens of organizations, up to about 1 million sales rows each.
- The API keeps no required user state in memory, so more copies can be run later (rate limits would then need a shared store).
- Slow work (import, forecast, embedding) can move to a separate worker process.

### Reliability
- An import either fully succeeds or leaves no rows behind (one database transaction).
- If Ollama is down, dashboards and forecasts still work. Only AI text features report "unavailable".
- Background jobs survive a restart and are safe to retry.
- Database backup and restore are documented and tested before any real customer data.

### Maintainability and observability
- Type hints in Python, strict TypeScript, linting and tests run in CI.
- Structured logs with a request ID.
- Core business calculations have unit tests with hand-checked expected values.

### Usability
- Clear error messages that say what to fix, without revealing internals.
- Works on current desktop browsers. Keyboard accessible forms.

## Gate: before any real business data

All must be true: MFA and RBAC working, isolation tests passing, organization deletion and restore replay proven, TLS and encryption at rest, backup restore proven, logs checked for leaks, dependency and secret scans clean, incident procedure written, legal review done.

## Constraints of the development machine

Checked on 2026-12-13: i5-12450HX, 11.7 GB RAM, NVIDIA RTX 2050 with 4 GB, 70.9 GB free disk, Windows 11.

- Use small models (about 3B parameters). A 7B model will not fit fully in 4 GB of GPU memory and will be slower.
- Docker, Ollama, the backend and a browser share under 12 GB of RAM, so keep the number of running services low.
- Multiple agents share one loaded model and run one after another.
