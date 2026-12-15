# Security Architecture

Status: **mostly design**. Phase 1 added repository checks, secret and dependency scanning, host header checking and localhost-only ports. Phase 2 added request validation, a body size limit, errors that reveal no internals, an exact CORS allowlist and logs without request content. Phase 3 added authentication, roles, Row-Level Security and audit records. MFA and re-authentication are not built. A control counts only after its test in [SECURITY_TEST_PLAN.md](SECURITY_TEST_PLAN.md) has run and passed.

Related: [threat model](THREAT_MODEL.md), [privacy policy](DATA_PRIVACY_POLICY.md), [test plan](SECURITY_TEST_PLAN.md).

## 1. Principles

| Principle | Plain meaning | Here |
|---|---|---|
| Privacy by design | Collect and keep as little as possible | Customers stored as codes, short retention |
| Defense in depth | Several independent locks | Backend checks **and** database policies |
| Zero trust | Being "inside" proves nothing | Every request, job and tool call is re-authorized |
| Least privilege | Only the rights needed | Separate database roles, per-agent tool lists |
| Secure defaults | Safe without extra setup | Private services, Viewer role, cloud AI off |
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
| Password rules | 12 to 128 characters, no forced periodic change. A short built-in list of common passwords is rejected, which is not a full breached-password check |
| Access token | Signed JWT (HS256), 10 minutes, carrying only user ID, session ID, issuer, audience and times. The client keeps it in memory and sends it as `Authorization: Bearer` |
| Refresh token | Random opaque string in an HttpOnly, Secure, SameSite=Strict cookie limited to `/api/v1/auth`. 7 days idle, 30 days maximum |
| Storage | Only hashes of refresh and CSRF tokens are stored. Access tokens are not stored |
| Rotation | Every refresh issues a new token and retires the old one |
| Reuse detection | A retired refresh token used again revokes the whole session (someone copied it) |
| Revocation | Every request checks the session is still active, so revocation is immediate |
| CSRF | Refresh and logout use a cookie, so they also require an `Origin` check and an `X-CSRF-Token` header matching a readable CSRF cookie and the hash stored on the session |
| Login with MFA | The password step returns a 5-minute challenge; the code step creates the session |
| MFA | TOTP authenticator app with one-time recovery codes. Required for Admins and Analysts before real data is used |
| Sensitive actions | Changing roles, disabling MFA, deleting data or the organization require password and MFA again |
| Brute force | Limits per account and per IP with growing delays (no permanent lockout, which an attacker could abuse). Same message for unknown email and wrong password |

**JWT with a session check:** the signature shows the token is ours and unaltered. The session, user and membership are still read on every request, so logout, removal and role changes apply at once. The cost is a signing key to protect (`NEXUS_JWT_SECRET`, at least 32 characters) and a database read per request. Changing the key invalidates all access tokens; refresh then issues new ones.

## 4. Authorization (role-based access control)

| Action | Admin | Analyst | Viewer |
|---|---|---|---|
| View dashboards, reports, forecasts, datasets, suppliers, document list | yes | yes | yes |
| Upload data and documents, manage suppliers, run forecasts, create reports | yes | yes | no |
| Delete datasets and documents (re-authentication) | yes | yes | no |
| Ask documents and agents | yes | yes | yes, read-only tools |
| Read own conversations (nobody reads another user's) | yes | yes | yes |
| See and decide approval requests | yes | yes | no |
| Manage workflows | yes | yes | no |
| Manage members, roles and settings; export and delete the organization | yes | no | no |
| Read audit log and AI monitoring | yes | no | no |
| Manage own password, MFA and sessions | yes | yes | yes |

Permissions are checked in the service layer, so the API, worker and agent tools share one rule. An endpoint without a declared permission is refused. The role is read from `memberships` on every request. Endpoint by endpoint: [API design](API_DESIGN.md).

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

`nexus_migrator`, `nexus_auth`, `nexus_app`, `nexus_worker`, `nexus_maintenance` and `nexus_backup`. Their rights and every table exception are in the [database design](DATABASE_DESIGN.md#database-roles). The superuser is used only for first-time setup.

This matters because superusers and `BYPASSRLS` roles **skip RLS**, and table owners skip it unless `FORCE` is set. The default user in the PostgreSQL Docker image is a superuser, so connecting the app with it would silently disable isolation.

### The worker

The `jobs` table holds only IDs. `nexus_worker` may see and claim jobs of all organizations but can change only status columns. It sets the organization from the claimed row before touching business data, and without that setting it sees none.

### What RLS does not do

- It does not stop an attacker who can run arbitrary SQL as the app role: they could set a different organization. SQL injection prevention is still essential.
- Foreign key and unique checks bypass RLS, which can reveal that a value exists. Unique constraints therefore include `organization_id`.
- Session, token and MFA tables are not tenant scoped. Database grants limit them to the `nexus_auth` role. Every exception is listed in the [database design](DATABASE_DESIGN.md#tables-with-special-rules).
- One process holds the credentials of several roles, so separate roles limit bugs and injection, not a full process takeover.

## 6. Data protection

| Area | Design |
|---|---|
| In transit | HTTPS only in production with HSTS. TLS to a database on another host. Plain HTTP only on localhost in development |
| At rest | Cloud disk, database and object storage encryption with managed keys |
| Field encryption | MFA secrets and agent checkpoints encrypted by the application with a key held outside the database |
| Backups | Encrypted, access restricted, restore tested on a schedule, deleted after 30 days |
| Secrets | Environment variables locally, a cloud secret manager in production. Different per environment, with a rotation procedure. `.env.example` holds placeholders only |
| Files | No public URLs. Downloads go through an authorized endpoint. Uploaded names are never used as paths |
| Logs | Only listed fields are logged: time, request ID, user ID, organization ID, method, route pattern, status, duration. Never passwords, tokens, cookies, prompts, answers or file contents |
| Audit log | Logins, role and MFA changes, uploads, deletions, exports, approvals, tool calls. Failures and denials go to security events. Append only. Fields are in the [database design](DATABASE_DESIGN.md#audit-and-security-records) |

Retention periods are defined once, in the [privacy policy](DATA_PRIVACY_POLICY.md). Deletion across restores is in section 9.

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

### Checkpoint isolation

LangGraph saves agent state ("checkpoints") in its own tables, keyed by `thread_id`. A hidden thread ID is **not** a security boundary, so we add the same database boundary as everywhere else.

After the library's `setup()` runs (as `nexus_migrator`), a migration does this for `checkpoints`, `checkpoint_blobs` and `checkpoint_writes`:

```sql
ALTER TABLE checkpoints ADD COLUMN organization_id uuid;
ALTER TABLE checkpoints ALTER COLUMN organization_id
  SET DEFAULT NULLIF(current_setting('app.current_org_id', true), '')::uuid;
ALTER TABLE checkpoints ALTER COLUMN organization_id SET NOT NULL;
-- then ENABLE and FORCE ROW LEVEL SECURITY with the tenant_isolation policy
```

The library does not know about the column; the default fills it. With no organization set, inserts fail and reads return nothing.

| Question | Answer |
|---|---|
| Who authorizes reads and writes? | The database policy, plus one function, `open_checkpointer(agent_run)`, which is the only way to get a checkpointer |
| How is ownership verified? | `agent_runs` is read under RLS for the logged-in organization. Another organization's run does not exist (404) |
| Where does the thread ID come from? | `agent_runs.thread_id`, a random UUID the server created. The client never sends a thread, namespace or checkpoint ID |
| How is the tenant set? | The library needs autocommit connections, so a transaction-only setting would be lost. Each run gets a **dedicated connection** with a session-level setting, closed afterwards and never returned to a shared pool |

**Authorizing a resume**

1. Authenticate and load the active organization and current role.
2. Load the approval request under RLS. Require Admin or Analyst.
3. Change `pending` to `approved` in one conditional `UPDATE` that also checks expiry. No row changed means `409`.
4. Check the stored payload against its hash.
5. Load the agent run; it must be waiting. Check the requester still has permission.
6. `open_checkpointer(run)`, resume, write the audit entry.

A rejection follows the same checks and resumes with "rejected".

**Deletion**

- Conversation expired or deleted: expire pending approvals, call `delete_thread` for each run, then delete messages and steps. Safe to retry.
- Organization deleted: delete that organization's rows from all three checkpoint tables, which also catches orphans, then verify the count is zero.

**Also required**

- Set `LANGGRAPH_STRICT_MSGPACK=true`. By default the checkpoint loader accepts any Python type found in the data.
- Encrypt with LangGraph's `EncryptedSerializer`. Some simple values and metadata may stay as plain JSON (to be confirmed), so state holds IDs, not business text.

**Unproven.** This has not been run. Phase 8 starts by proving it (ST-28) against the pinned library version. If it fails, we stop and you choose: our own checkpointer (more code to maintain) or a schema and role per organization (strong, heavy to operate).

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

## 9. Deletion and backup restoration

Restoring a backup would bring back data deleted after that backup was taken. A **deletion ledger** prevents this.

| Property | Design |
|---|---|
| Location | Outside the database and its backups: separate storage with its own credentials, append only, versioned. In development, a local folder ignored by Git |
| Contents | Sequence number, organization ID, scope (organization, dataset, document, conversation, user), object ID, state, time. No names or business data |
| States | `requested`, `cancelled`, `started`, `completed` |
| Order | The ledger is written **before** data is deleted. If that write fails, nothing is deleted |
| Lifetime | 1 year, and always longer than the oldest restorable backup (30 days). No untracked snapshots or copies |

**Restore procedure**

1. Restore database and files into an isolated environment: no user traffic, workers and workflows off.
2. The database records each ledger entry it has applied (`applied_deletions`), in the same transaction as the deletion. After a restore, entries are missing, so readiness fails. The same check catches a deletion that crashed halfway.
3. The maintenance role replays entries: `started` or `completed` deletions are purged again; `requested` ones return to pending with their original deadline; `cancelled` ones are ignored.
4. Run the retention job, so expired data does not return.
5. Verify zero rows and files remain for deleted scopes, and run the isolation tests.
6. Record the replayed entries. Only then does the app report ready.

If the ledger cannot be read or has a gap, the app stays not ready.

```mermaid
flowchart LR
    B["Encrypted backup"] --> R["Isolated restore<br/>no traffic"]
    L[("Deletion ledger<br/>separate storage")] --> P["Replay deletions<br/>and retention"]
    R --> P --> V["Verify"] --> O["Ready for traffic"]
```

## 10. Infrastructure and supply chain

- Database, Ollama and worker have no public ports. In development, Docker ports are bound to `127.0.0.1`.
- Containers run as non-root, with pinned image versions, memory limits and no Docker socket.
- CI checks: secret scanning, dependency vulnerabilities, static analysis (SAST), container scan. Dynamic scan (DAST) against a test deployment.
- Lock files are committed. New dependencies are explained and reviewed.
- Model versions are recorded so a silent change can be noticed.

### Repository rules

The repository stays **private** for now. A licence is decided before it is made public. The rules apply already, because history becomes public later.

- Only code, documentation, tests and synthetic data.
- Secret scanning with gitleaks before commit and in CI. GitHub push protection once public.
- A committed secret is treated as leaked: rotate it. Deleting the commit is not enough.
- Before going public: scan the whole history and review every data file.
- Use a GitHub no-reply address for commits if you do not want your email public.

## 11. Monitoring and incident response

**Watch for:** repeated failed logins, refresh token reuse, denied cross-organization requests, unusual export or deletion volume, role changes, rejected tool calls, rate limit hits.

**Incident steps**

1. Record the time and what was seen.
2. Contain: revoke sessions, disable accounts, rotate secrets, take the service offline if needed.
3. Preserve logs and a database copy before changing things.
4. Assess which organizations and data were affected.
5. Notify within legal deadlines. CERT-In's 2022 directions require reporting certain cyber incidents **within 6 hours**, and DPDP adds breach notification duties. Get legal advice before launch.
6. Fix, add a regression test, write up what happened.

## 12. Compromised account

| Compromised | What the attacker can do | What limits it | Response |
|---|---|---|---|
| Stolen access token | Act as the user for up to 10 minutes | Short life, revocable | Revoke session |
| Stolen refresh cookie | Keep access until detected | Rotation and reuse detection | Automatic session revocation |
| Stolen password, MFA on | Nothing without the second factor | MFA | Reset password, review attempts |
| Viewer | Read that organization's dashboards and reports | No writes, no approvals | Disable, review audit log |
| Analyst | Read, upload, delete data, approve drafts | Re-authentication for deletion, audit log, backups | Revoke, restore, review approvals |
| Admin | Everything in that organization | MFA, re-authentication, deletion grace period | Operator-assisted recovery |
| Server or database administrator | Potentially all organizations | Outside what the application can prevent | Full incident process, rotate everything |

In every user-account case the attacker stays inside one organization. Data already copied cannot be recalled.

## 13. Remaining limitations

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
11. Checkpoint isolation depends on library internals and is unproven until Phase 8.
12. Deletion replay depends on the ledger being intact. Audit records are not tamper-proof against a database administrator.
