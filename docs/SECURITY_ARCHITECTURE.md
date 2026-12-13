# Security Architecture

Status: **design only**. Nothing here is implemented or tested. A control counts only after its test in [SECURITY_TEST_PLAN.md](SECURITY_TEST_PLAN.md) has run and passed.

Related: [threat model](THREAT_MODEL.md), [privacy policy](DATA_PRIVACY_POLICY.md), [test plan](SECURITY_TEST_PLAN.md).

## 1. Principles

| Principle | Plain meaning | Here |
|---|---|---|
| Privacy by design | Collect and keep as little as possible | Customers stored as codes, short retention |
| Defense in depth | Several independent locks | Backend checks **and** database policies |
| Zero trust | Being "inside" proves nothing | Every request, job and tool call is re-authorized |
| Least privilege | Only the rights needed | Separate database roles, per-agent tool lists |
| Secure defaults | Safe without extra setup | Private services, viewer role, cloud AI off |
| Fail closed | When unsure, refuse | No tenant context means no rows |

## 2. Trust boundaries

A trust boundary is where data crosses from something we trust less to something we trust more. Every crossing is checked.

```mermaid
flowchart TB
    subgraph PUBLIC["Untrusted: internet"]
        B["Browser"]
    end
    subgraph EDGE["Edge: the only public entry"]
        RP["TLS reverse proxy<br/>static frontend, size and rate limits"]
    end
    subgraph APP["Application network"]
        API["FastAPI<br/>authentication, authorization"]
        W["Worker<br/>file parsing, ML, embeddings"]
    end
    subgraph PRIVATE["Private network: no public ports"]
        DB[("PostgreSQL + pgvector<br/>Row-Level Security")]
        FS[["File storage<br/>one folder per organization"]]
        OL["Ollama<br/>cloud features off"]
    end

    B -->|HTTPS| RP --> API
    API -->|role nexus_app| DB
    W -->|role nexus_worker| DB
    API --> FS
    W --> FS
    API --> OL
    W --> OL
```

The LLM sits **outside** the trust boundary in one important sense: whatever it outputs is treated as untrusted input.

## 3. Authentication

| Item | Design |
|---|---|
| Password hashing | Argon2id. At least 19 MiB memory, 2 iterations, parallelism 1 (OWASP minimum). Tuned upward after measuring |
| Password rules | Minimum 12 characters, common passwords rejected, no forced periodic change |
| Access token | Random opaque string, 10 minutes, kept only in browser memory, sent as `Authorization: Bearer` |
| Refresh token | Random opaque string in an HttpOnly, Secure, SameSite=Strict cookie limited to `/api/v1/auth`. 7 days idle, 30 days maximum |
| Storage | Only hashes of tokens are stored |
| Rotation | Every refresh issues a new token and retires the old one |
| Reuse detection | A retired refresh token used again revokes the whole session (someone copied it) |
| Revocation | Every request checks the session is still active, so revocation is immediate |
| CSRF | Refresh and logout use a cookie, so they also require an `Origin` check and a CSRF header |
| MFA | TOTP authenticator app with one-time recovery codes. Required for owners and managers before real data is used |
| Sensitive actions | Changing roles, disabling MFA, deleting data or the organization require password and MFA again |
| Brute force | Limits per account and per IP with growing delays (no permanent lockout, which an attacker could abuse). Same message for unknown email and wrong password |

**Why opaque tokens instead of JWT:** we look up the session on every request anyway to check roles and revocation, so a signed token would add a signing key to protect and save nothing.

## 4. Authorization (role-based access control)

| Action | Owner | Manager | Viewer |
|---|---|---|---|
| View dashboards and reports | yes | yes | yes |
| Upload data, run forecasts, create reports | yes | yes | no |
| Ask documents and agents | yes | yes | yes, read-only tools |
| Upload or delete documents and datasets | yes | yes | no |
| Approve sensitive actions | yes | yes | no |
| Manage members, roles, settings, delete organization | yes | no | no |
| Read audit log | yes | no | no |

Permissions are checked in the service layer, so the API, worker and agent tools share one rule. An endpoint without a declared permission is refused.

## 5. Multi-tenant isolation

Five layers. A mistake in one should be caught by another.

| Layer | Control |
|---|---|
| 1. Identity | Organization comes from the server-side session and a membership check. Never from the request body, URL, header or LLM |
| 2. Service | Queries filter by organization and check the role |
| 3. Database | Row-Level Security (RLS) on every tenant table, plus composite foreign keys |
| 4. Files and vectors | Server-built paths under `storage/{organization_id}/`, vector search under the same RLS |
| 5. Agents | Tools receive the organization from server context. It is not a parameter the model can fill in |

### How RLS works here

```sql
ALTER TABLE sales_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_records FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON sales_records
  USING      (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
```

At the start of **every transaction** the backend runs:

```sql
SELECT set_config('app.current_org_id', :organization_id, true);  -- true = this transaction only
```

- If the setting is missing, the comparison matches nothing. That is fail closed.
- "This transaction only" stops one request's organization leaking to the next through a pooled connection.
- `USING` limits which rows can be read or changed. `WITH CHECK` stops writing rows into another organization.

### Database roles

| Role | Used by | Rights |
|---|---|---|
| Superuser | First-time setup only | Never used by the application |
| `nexus_migrator` | Alembic | Owns tables |
| `nexus_app` | API | Read and write data. No ownership, no `BYPASSRLS` |
| `nexus_worker` | Worker | Like `nexus_app`, plus it may claim jobs across organizations |
| `nexus_backup` | Backup job | Read everything. Output is encrypted |

This matters because superusers and `BYPASSRLS` roles **skip RLS**, and table owners skip it unless `FORCE` is set. The default user in the PostgreSQL Docker image is a superuser, so connecting the app with it would silently disable isolation.

### The worker

The `jobs` table holds only IDs. `nexus_worker` may read the queue for all organizations, then sets `app.current_org_id` from the claimed job before touching business data.

### What RLS does not do

- It does not stop an attacker who can run arbitrary SQL as the app role: they could set a different organization. SQL injection prevention is still essential.
- Foreign key and unique checks bypass RLS, which can reveal that a value exists. Unique constraints therefore include `organization_id`.
- Identity tables (`users`, `sessions`, `refresh_tokens`, MFA data) are not tenant scoped, because one user may belong to several organizations. Only the authentication service uses them.
- LangGraph checkpoint tables have no organization column. See section 7.

## 6. Data protection

| Area | Design |
|---|---|
| In transit | HTTPS only in production with HSTS. TLS to a database on another host. Plain HTTP only on localhost in development |
| At rest | Cloud disk, database and object storage encryption with managed keys |
| Field encryption | MFA secrets and agent checkpoints encrypted by the application with a key held outside the database |
| Backups | Encrypted, access restricted, restore tested on a schedule, deleted after 30 days |
| Secrets | Environment variables locally, a cloud secret manager in production. Different per environment, with a rotation procedure. `.env.example` holds placeholders only |
| Files | No public URLs. Downloads go through an authorized endpoint. Uploaded names are never used as paths |
| Logs | Only listed fields are logged: time, request ID, user ID, organization ID, route, status, duration. Never passwords, tokens, cookies, prompts, answers or file contents |
| Audit log | Logins, failures, role and MFA changes, uploads, deletions, exports, approvals, tool calls. The app can insert and read, not change or delete |

Retention and deletion are in the [privacy policy](DATA_PRIVACY_POLICY.md).

## 7. AI and RAG security

**Assume prompt injection will sometimes succeed.** A language model cannot reliably separate instructions from data. So the protection is limiting what a fooled model can do.

| Threat | Control |
|---|---|
| Instructions hidden in a document or cell | Content is passed as quoted data. No control depends on the model obeying |
| Retrieving another tenant's chunks | RLS plus explicit organization filter on vector search. Citations must be among the retrieved chunk IDs |
| Unauthorized tool use | Effective permission = user's role AND the agent's tool list AND the organization's settings. Checked in code on every call |
| Dangerous tool arguments | Pydantic validation. No SQL, shell, file path or URL tools |
| Sensitive actions | Human approval. The approver sees the exact stored payload, and only that payload runs. Approvals expire |
| Unsafe output | Rendered as text or sanitized Markdown. Remote images and automatic links disabled, because a crafted image URL can send data out. Content Security Policy set |
| Invented numbers | Figures shown in the UI come from tool results, not from model prose |
| Runaway agent | Step, time and rate limits per run |

**Agent memory.** LangGraph checkpoints are stored by thread ID only. The thread ID is read from an `agent_runs` row fetched under RLS, never accepted from the client. Checkpoints are encrypted, store IDs rather than raw documents, and are deleted with `delete_thread` when the conversation expires.

## 8. The Ollama privacy boundary

Business text goes: backend → Ollama on infrastructure we control → backend. It does not need to leave.

| Rule | Reason |
|---|---|
| Listen on `127.0.0.1` or a private network only | Ollama's local API has no login |
| Set `OLLAMA_NO_CLOUD=1` | Disables Ollama's cloud models and web search |
| Only an allowlist of local models can be configured | Stops a cloud model being selected by mistake |
| Keep `OLLAMA_DEBUG_LOG_REQUESTS` off | It writes request bodies to disk |
| Keep LangSmith tracing off | It would send prompts to an external service |
| No third-party analytics, fonts or scripts in the frontend | Nothing about users leaves through the browser |

What still crosses the internet: downloading models and packages. No business data is involved.

**External AI providers** are not part of the design. Adding one needs your approval, a reviewed data agreement, and per-organization consent.

## 9. Infrastructure and supply chain

- Database, Ollama and worker have no public ports. In development, Docker ports are bound to `127.0.0.1`.
- Containers run as non-root, with pinned image versions, memory limits and no Docker socket.
- CI checks: secret scanning, dependency vulnerabilities, static analysis (SAST), container scan. Dynamic scan (DAST) against a test deployment.
- Lock files are committed. New dependencies are explained and reviewed.
- Model versions are recorded so a silent change can be noticed.

### Public repository rules

- Only code, documentation, tests and synthetic data.
- Secret scanning before commit and in CI, plus GitHub push protection once public.
- A committed secret is treated as leaked: rotate it. Deleting the commit is not enough.
- Use a GitHub no-reply address for commits if you do not want your email public.

## 10. Monitoring and incident response

**Watch for:** repeated failed logins, refresh token reuse, denied cross-organization requests, unusual export or deletion volume, role changes, rejected tool calls, rate limit hits.

**Incident steps**

1. Record the time and what was seen.
2. Contain: revoke sessions, disable accounts, rotate secrets, take the service offline if needed.
3. Preserve logs and a database copy before changing things.
4. Assess which organizations and data were affected.
5. Notify within legal deadlines. CERT-In's 2022 directions require reporting certain cyber incidents **within 6 hours**, and DPDP adds breach notification duties. Get legal advice before launch.
6. Fix, add a regression test, write up what happened.

## 11. Compromised account

| Compromised | What the attacker can do | What limits it | Response |
|---|---|---|---|
| Stolen access token | Act as the user for up to 10 minutes | Short life, revocable | Revoke session |
| Stolen refresh cookie | Keep access until detected | Rotation and reuse detection | Automatic session revocation |
| Stolen password, MFA on | Nothing without the second factor | MFA | Reset password, review attempts |
| Viewer | Read that organization's dashboards and reports | No writes, no approvals | Disable, review audit log |
| Manager | Read, upload, delete data, approve drafts | Re-authentication for deletion, audit log, backups | Revoke, restore, review approvals |
| Owner | Everything in that organization | MFA, re-authentication, deletion grace period | Operator-assisted recovery |
| Server or database administrator | Potentially all organizations | Outside what the application can prevent | Full incident process, rotate everything |

In every user-account case the attacker stays inside one organization. Data already copied cannot be recalled.

## 12. Remaining limitations

1. No design makes prompt injection impossible.
2. RLS and application checks do not protect against a compromised server or database administrator.
3. Data is readable by the application, so this is not end-to-end encryption.
4. No email service yet: no automatic password reset or security alerts.
5. Rate limits held in one process's memory reset on restart and are not shared between copies.
6. TOTP can be phished. Passkeys would be stronger.
7. Deleted data remains in encrypted backups until they expire.
8. Per-organization restore from backup is not supported.
9. Parsers for PDF and other files may have unknown vulnerabilities.
10. No independent penetration test or legal review has been done.
