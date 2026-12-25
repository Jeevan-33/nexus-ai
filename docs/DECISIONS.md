# Decisions and Risks

**Confirmed** = you decided it (2026-12-13). **Proposed** = awaiting your approval.

## Architecture decisions

| ID | Decision | Why | Alternative and trade-off | Status |
|---|---|---|---|---|
| D-01 | Modular monolith | Simple to run and debug | Microservices: independent scaling, much more complexity | Confirmed |
| D-02 | One repository for backend and frontend | Changes to both land in one commit | Separate repos: more coordination | Proposed |
| D-03 | Shared tables with `organization_id`, backend authorization **and** Row-Level Security | Two independent enforcement layers | Database per customer: stronger isolation, harder to operate | Confirmed |
| D-04 | **Changed in Phase 3:** 10-minute JWT access token plus rotating refresh cookie, with the session checked on every request | You asked for JWT. The session check keeps logout and role changes immediate | Opaque tokens: no signing key. JWT without a session check: no database read, but revocation waits for expiry | Confirmed |
| D-05 | Code calculates, LLM explains | Numbers stay correct and testable | LLM-written SQL: flexible, can be wrong or unsafe | Confirmed |
| D-06 | Agents use a fixed list of tools behind one gateway | Limits what a manipulated model can do | Free code execution: powerful and dangerous | Proposed |
| D-07 | pgvector inside PostgreSQL | One database, same RLS for vectors | Vector database: scales further, separate access control | Proposed |
| D-08 | PostgreSQL job table with a worker (postponed in Phase 6: training runs in the request) | Survives restarts, no extra service | BackgroundTasks: jobs lost on restart. Celery + Redis: more parts | Proposed |
| D-09 | Local Ollama only, cloud features off | Data stays on our infrastructure | Hosted APIs: better quality, data leaves | Proposed |
| D-10 | Fixed schema with column mapping | Every feature works on every dataset | Dynamic tables: very hard to analyze safely | Proposed |
| D-11 | Approvals only create internal drafts | No external or financial effect in V1 | Sending real orders: needs much stronger controls | Proposed |
| D-12 | India first: INR, DD/MM/YYYY, Asia/Kolkata, ISO 8601 API, UTC storage, held as configurable organization settings | Matches target market, leaves room to expand | Multi-currency now: unneeded complexity | Confirmed |
| D-13 | Retail first | Focus | Retail and distribution together: broader, vaguer | Confirmed |
| D-14 | RAG in phase 7, multi-agent in 8, automation in 9 | Core platform first | Early agents: nothing reliable to call | Confirmed |
| D-15 | Repository private for now, synthetic data only, licence decided before publishing | Nothing exposed early | Public now: visible portfolio, licence and scanning needed first | Confirmed |
| D-16 | PostgreSQL moves from phase 1 to 2a | Phase 1 was to have no database features, and it is easier to review with the roles and policies that use it | Add an unused database in phase 1: earlier setup, superuser defaults to manage | Proposed |

## What changed from the first Phase 0 draft

| Before | Now | Why |
|---|---|---|
| Retail or distribution | Retail first | Your decision |
| Long-lived server session cookie | Short-lived access token + rotating refresh token | Security addendum |
| RLS an optional later layer | RLS required from phase 2a, with separate database roles | Your decision |
| Roles owner and member, in V1 | Admin, Analyst, Viewer, in MVP | RBAC requirement |
| No MFA | TOTP for Admins and Analysts | Security addendum |
| One analyst agent | Coordinator with specialists | You asked for multi-agent in phase 8 |
| Approvals in phase 9 | Approvals arrive with agents in phase 8, automation in 9 | An agent must never exist without the control |
| Original files kept | Deleted after 7 days | Privacy by design |
| Audit log late | From phase 2a | Needed to investigate anything |
| Phase 2 | Split into 2a and 2b | Too large to review at once |
| No suppliers or customers | Suppliers, and customers as codes only | Your scope, data minimization |

## Security decisions needing your approval

Your Phase 3 brief settled A-1 (JWT, see D-04) and A-2 (Admin, Analyst, Viewer). A-3 (MFA) was not in the brief and is still open. A-17 changed: basic member management was built in Phase 3 so that the roles can be used. A-12 is built.

| ID | Decision | Recommendation | Alternative |
|---|---|---|---|
| A-1 | Token design and lifetimes (10 min, 7 days idle, 30 days maximum) | Approve, opaque tokens | JWT |
| A-2 | Roles and the permission table | Approve | Add more roles |
| A-3 | MFA | TOTP in phase 2b, mandatory for Admins and Analysts before real data | Passkeys: stronger, more work |
| A-4 | Retention periods | As in the privacy policy | Longer or shorter |
| A-5 | Customer data | Codes only | Store contact details |
| A-8 | No external AI providers, Ollama cloud disabled | Approve | Hosted model with a data agreement |
| A-9 | Real-data gate | Approve | None recommended |
| A-10 | Security dependencies (Argon2id, TOTP, encryption libraries, scanners) | Approve in principle, each explained when added | Fewer controls |
| A-11 | Checkpoint isolation | `organization_id` and RLS on LangGraph's tables, dedicated connection per run, proof first in phase 8 | Own checkpointer, or schema per organization |
| A-12 | Separate `nexus_auth` database role (replaces A-6) | Approve: bugs in business code cannot read password hashes | One application role: simpler, weaker |
| A-13 | Worker access to the job queue | Column-limited grants | `SECURITY DEFINER` claim function: tighter, harder to test |
| A-14 | Audit data: source IP on sensitive actions, kept 1 year, at most 180 days after organization deletion | Approve, confirm with a lawyer | Delete at once, or keep the full year |
| A-15 | Deletion ledger in separate append-only storage, kept 1 year | Approve | A key per organization destroyed on deletion: stronger, key management needed |
| A-16 | Conversations visible only to their creator. Approval records kept 1 year, pending ones expire in 7 days | Approve | Admin can read all conversations |
| A-17 | When to build member management | Phase 11, so until then each MVP organization has one Admin | Phase 2b: roles usable in the MVP, but a larger phase and an invitation method without email |
| A-18 | Static analysis while private | Semgrep Community Edition and Ruff | Paid GitHub Code Security for CodeQL |

A-6 is replaced by A-12. A-7 (when to publish) is settled by D-15.

## Project risks

| Risk | Impact | Response |
|---|---|---|
| Small local model makes poor tool choices, worse with several agents | Unreliable agents | Few clear tools, schema validation, evaluation set, simple routing fallback |
| Limited RAM and GPU memory | Slowness or crashes | Small models, few services, agents run one at a time |
| Security scope slows delivery | MVP takes longer | Build controls with the feature they protect |
| Documents mistaken for protection | False confidence | A control counts only when its test passes |
| Too little sales history | Weak forecasts | Minimum history, baseline fallback, warning |
| Stock-outs hide real demand | Forecast too low | Flag periods where stock was zero |
| Messy real-world CSVs | Failed imports | Mapping step, clear row errors |
| Scope too large | Nothing finished | Strict phases, MVP first |
| Assumed customer need is wrong | Product nobody wants | Interview retail owners early |

Security threats are in [THREAT_MODEL.md](THREAT_MODEL.md).

## Open questions

1. Licence: decide before the repository is made public.
