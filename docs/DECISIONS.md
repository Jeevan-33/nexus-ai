# Decisions and Risks

**Confirmed** = you decided it (2026-12-13). **Proposed** = awaiting your approval.

## Architecture decisions

| ID | Decision | Why | Alternative and trade-off | Status |
|---|---|---|---|---|
| D-01 | Modular monolith | Simple to run and debug | Microservices: independent scaling, much more complexity | Confirmed |
| D-02 | One repository for backend and frontend | Changes to both land in one commit | Separate repos: more coordination | Proposed |
| D-03 | Shared tables with `organization_id`, backend authorization **and** Row-Level Security | Two independent enforcement layers | Database per customer: stronger isolation, harder to operate | Confirmed |
| D-04 | **Changed:** 10-minute opaque access token plus rotating refresh cookie | Meets the short-lived token requirement and stays instantly revocable | JWT: self-contained, but needs signing keys and revocation workarounds | Proposed |
| D-05 | Code calculates, LLM explains | Numbers stay correct and testable | LLM-written SQL: flexible, can be wrong or unsafe | Confirmed |
| D-06 | Agents use a fixed list of tools behind one gateway | Limits what a manipulated model can do | Free code execution: powerful and dangerous | Proposed |
| D-07 | pgvector inside PostgreSQL | One database, same RLS for vectors | Vector database: scales further, separate access control | Proposed |
| D-08 | PostgreSQL job table with a worker | Survives restarts, no extra service | BackgroundTasks: jobs lost on restart. Celery + Redis: more parts | Proposed |
| D-09 | Local Ollama only, cloud features off | Data stays on our infrastructure | Hosted APIs: better quality, data leaves | Proposed |
| D-10 | Fixed schema with column mapping | Every feature works on every dataset | Dynamic tables: very hard to analyze safely | Proposed |
| D-11 | Approvals only create internal drafts | No external or financial effect in V1 | Sending real orders: needs much stronger controls | Proposed |
| D-12 | INR, DD/MM/YYYY, Asia/Kolkata, ISO 8601 API, UTC storage | Matches target market | Multi-currency: later | Confirmed |
| D-13 | Retail first | Focus | Retail and distribution together: broader, vaguer | Confirmed |
| D-14 | RAG in phase 7, multi-agent in 8, automation in 9 | Core platform first | Early agents: nothing reliable to call | Confirmed |
| D-15 | Public repository with synthetic data only | Portfolio without exposing anything real | Private: less visible | Confirmed (timing proposed) |

## What changed from the first Phase 0 draft

| Before | Now | Why |
|---|---|---|
| Retail or distribution | Retail first | Your decision |
| Long-lived server session cookie | Short-lived access token + rotating refresh token | Security addendum |
| RLS an optional later layer | RLS required from phase 2a, with separate database roles | Your decision |
| Roles owner and member, in V1 | Owner, manager, viewer, in MVP | RBAC requirement |
| No MFA | TOTP for owners and managers | Security addendum |
| One analyst agent | Coordinator with specialists | You asked for multi-agent in phase 8 |
| Approvals in phase 9 | Approvals arrive with agents in phase 8, automation in 9 | An agent must never exist without the control |
| Original files kept | Deleted after 7 days | Privacy by design |
| Audit log late | From phase 2a | Needed to investigate anything |
| Phase 2 | Split into 2a and 2b | Too large to review at once |
| No suppliers or customers | Suppliers, and customers as codes only | Your scope, data minimization |

## Security decisions needing your approval

| ID | Decision | Recommendation |
|---|---|---|
| A-1 | Token design and lifetimes (10 min, 7 days idle, 30 days maximum) | Approve. Opaque, not JWT |
| A-2 | Roles and the permission table | Owner, manager, viewer. Invitations in V1 |
| A-3 | MFA | TOTP built in phase 2b, optional in development, mandatory for owners and managers before real data |
| A-4 | Retention periods | As listed in the privacy policy |
| A-5 | Customer data | Codes only, no contact details |
| A-6 | Identity tables outside tenant RLS | Accept, protected by the authentication service and tests |
| A-7 | When to make the repository public | After phase 1 scanning works |
| A-8 | No external AI providers, Ollama cloud disabled | Approve. You set `OLLAMA_NO_CLOUD=1` on your machine in phase 1 |
| A-9 | Real-data gate | No real business data until every item passes |
| A-10 | Extra security dependencies (Argon2id, TOTP, encryption libraries and scanners) | Approve in principle, each explained and pinned when added |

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

## Other open questions

1. Which licence for the public repository? Without one, others may read the code but have no permission to reuse it.
2. Will real users be only in India? This affects law and cloud region.
