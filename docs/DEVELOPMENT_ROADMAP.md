# Development Roadmap

Each phase ends with tests, manual verification, documentation and your approval. You push after every two phases. No phase starts without it. Security is built into each phase, not added at the end.

```mermaid
flowchart TD
    P0["Phase 0: Planning"] --> P1["Phase 1: Development foundation"]
    P1 --> P2["Phase 2: Backend foundation"]
    P2 --> P2A["Phase 2a: Database and tenant isolation"]
    P2A --> P2B["Phase 2b: Authentication, roles and MFA"]
    P2B --> P3["Phase 3: Data ingestion and synthetic dataset generator"]
    P3 --> P4["Phase 4: Analytics dashboard"]
    P4 --> P5["Phase 5: Reports and first LLM integration"]
    P4 --> P6["Phase 6: Forecasting and reorder suggestions"]
    P5 --> M{{"MVP release"}}
    P6 --> M
    M --> P7["Phase 7: RAG"]
    P7 --> P8["Phase 8: Multi-agent system and approvals"]
    P8 --> P9["Phase 9: Workflow automation"]
    P9 --> P10["Phase 10: Monitoring and evaluation"]
    P10 --> P11["Phase 11: Production hardening and deployment"]
```

| Phase | Name | Builds | Security work and tests | Done when |
|---|---|---|---|---|
| 0 | Planning | These documents | Threat model, security design | You approve |
| 1 | Development foundation | Git repo (private), FastAPI health endpoint, React shell, Docker for development, lint, tests, CI, pinned versions | `.gitignore`, secret, dependency and static scanning, localhost-only ports (ST-17, 25, 32) | One documented set of commands runs everything and checks pass |
| 2 | Backend foundation | `/api/v1`, error format, request validation, JSON logs, request IDs, CORS, readiness, API docs | Errors and logs reveal no input or internals, body size limit, exact CORS origins | Valid, invalid and wrong-method requests are tested |
| 2a | Database and tenant isolation (done, in your "Phase 3") | PostgreSQL in Docker, migrations, database roles, organizations and settings, users, memberships, products, suppliers, audit and security event tables | Row-Level Security, tenant context, localhost-only database port (ST-08, 09, 11, 26) | Isolation proven at database level |
| 2b | Authentication and roles (done, in your "Phase 3"; MFA not built) | Registration, login, sessions, roles, organization settings, audit log view | Argon2id, token rotation, TOTP, rate limits (ST-01 to 07, 18, 23) | A user cannot read or exceed another's rights |
| 3 | Data ingestion and synthetic dataset generator | CSV upload, mapping, validation, supplier management, synthetic generator | Upload defences, file isolation, retention command, deletion ledger writes (ST-10, 12, 15, 16) | Bad files import nothing and explain why |
| 4 | Analytics dashboard | Analytics queries and charts, INR and date formatting | Isolation and role tests on every new endpoint | Totals match hand-checked values |
| 5 | Reports and first LLM integration | Reports with an LLM summary, AI call metrics | Ollama boundary, output sanitizing (ST-20, 21) | Report works with Ollama on and off |
| 6 | Forecasting and reorder suggestions | Jobs table and worker, forecasting, reorder list | Worker limits, job limits (ST-27) | Accuracy reported against a baseline |
| 7 | RAG | Document upload, embeddings, cited answers | PDF limits, tenant vector search, injection tests (ST-13, 19) | A question set scores retrieval and refusals, no cross-tenant results |
| 8 | Multi-agent system and approvals | Coordinator and specialist agents, approval pause and resume, draft purchase orders | Checkpoint isolation proof first, then tool gateway and approvals (ST-22, 28, 29) | No sensitive action without approval |
| 9 | Workflow automation | Scheduled and rule-based workflows | Named user's permissions, never self-approve (ST-31) | Automation is auditable and can be switched off |
| 10 | Monitoring and evaluation | Monitoring page, evaluation suite, message feedback | Security event alerts (ST-33) | Regressions are visible |
| 11 | Production hardening and deployment | Deployment, backups, member management, data export, organization deletion, incident runbook | TLS, encryption at rest, export escaping, image and dynamic scans, restore drill (ST-14, 24, 30) | Real-data gate satisfied |

## MVP versus postponed

**MVP (phases 1 to 6):** login, roles, MFA, upload, validation, dashboard, reports, forecasting, reorder suggestions.

**V1 portfolio release (phases 7 to 11):** document Q&A, multi-agent AI, approvals, automation, monitoring, deployment.

**Later:** distribution features, integrations, Excel and PDF export, billing, mobile, real-time streaming, sending orders to suppliers, fine-tuning, passkeys.

**Why RAG and agents come after the MVP:** agents are only useful when they have trustworthy tools to call. Those tools are the analytics and forecasting built in phases 4 and 6.

**Releasing is not the same as accepting real data.** The MVP is demonstrated with synthetic data. Real business data waits for the gate in [REQUIREMENTS.md](REQUIREMENTS.md), which needs parts of phase 11.

## Added only when needed

| Item | Trigger |
|---|---|
| Redis | The PostgreSQL job queue, caching or shared rate limits become a measured need |
| LangChain | A specific component saves real work |
| Vector index | Search latency is measurably too high |
| XGBoost | Phase 6, after baselines exist |
| Microservices | A real scaling or operational need |
