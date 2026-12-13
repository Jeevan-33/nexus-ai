# Development Roadmap

Each phase ends with tests, manual verification, documentation, a commit and your approval. No phase starts without it. Security is built into each phase, not added at the end.

```mermaid
flowchart TD
    P0["0 Planning"] --> P1["1 Foundation"]
    P1 --> P2A["2a Database and tenant isolation"]
    P2A --> P2B["2b Authentication, roles, MFA"]
    P2B --> P3["3 Data upload"]
    P3 --> P4["4 Analytics dashboard"]
    P4 --> P5["5 Reports + first LLM use"]
    P4 --> P6["6 Forecasting and reorder"]
    P5 --> M{{"MVP release"}}
    P6 --> M
    M --> P7["7 Document Q&A (RAG)"]
    P7 --> P8["8 Multi-agent AI and approvals"]
    P8 --> P9["9 Workflow automation"]
    P9 --> P10["10 AI monitoring and evaluation"]
    P10 --> P11["11 Hardening and deployment"]
```

| Phase | Builds | Security work in the phase | Done when |
|---|---|---|---|
| 0 | These documents | Threat model, security design | You approve |
| 1 | Git repo, FastAPI health endpoint, React shell, PostgreSQL in Docker, lint, tests, CI, pinned versions | `.gitignore`, secret and dependency scanning, static analysis, localhost-only ports (ST-17, ST-25) | One documented set of commands runs everything and checks pass |
| 2a | Migrations, organizations, users, products, suppliers | Database roles, RLS, tenant context, audit log (ST-08, 09, 11) | Isolation proven at database level |
| 2b | Registration, login, sessions, roles | Argon2id, token rotation, TOTP MFA, rate limits (ST-01 to 07, 18, 23) | A user cannot read or exceed another's rights |
| 3 | CSV upload, mapping, validation, synthetic data generator | Upload defences, file isolation, retention job (ST-10, 12, 15, 16) | Bad files import nothing and explain why |
| 4 | Analytics queries and charts, INR and date formatting | Isolation tests on every new endpoint | Totals match hand-checked values |
| 5 | Reports with an LLM summary, AI call metrics | Ollama boundary, output sanitizing, export escaping (ST-14, 20, 21) | Report works with Ollama on and off |
| 6 | Job queue and worker, forecasting, reorder list | Worker tenant context, job limits | Accuracy reported against a baseline |
| 7 | Document upload, embeddings, cited answers | PDF limits, tenant vector search, injection tests (ST-13, 19) | A question set scores retrieval and refusals, no cross-tenant results |
| 8 | Coordinator and specialist agents, approval pause and resume, draft purchase orders | Tool gateway, approval controls, encrypted checkpoints (ST-22) | No sensitive action without approval |
| 9 | Scheduled and rule-based workflows | Workflows run with a named user's permissions and never self-approve | Automation is auditable and can be switched off |
| 10 | Monitoring page, evaluation suite | Security event alerts | Regressions are visible |
| 11 | Production deployment, backups, incident runbook | TLS, encryption at rest, image and dynamic scans, restore drill (ST-24) | Real-data gate satisfied |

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
