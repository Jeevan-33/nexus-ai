# Database Design

This is the initial design. Each table is created by an Alembic migration in the phase that first needs it (see the roadmap).

## Conventions

- Primary keys are UUIDs.
- Moments are `timestamptz` (stored as UTC, shown in Asia/Kolkata). Business calendar days such as `sold_on` are `date` and are never timezone-shifted.
- Money is `NUMERIC(14,2)`, never floating point. Currency is INR.
- **Every tenant table has a `NOT NULL organization_id` with Row-Level Security enabled and forced.**

## Identity and access

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ MEMBERSHIPS : has
    USERS ||--o{ MEMBERSHIPS : joins
    USERS ||--o{ SESSIONS : opens
    SESSIONS ||--o{ REFRESH_TOKENS : rotates
    USERS ||--o| MFA_METHODS : secures
    USERS ||--o{ RECOVERY_CODES : holds
    USERS ||--o{ LOGIN_CHALLENGES : receives

    ORGANIZATIONS {
        uuid id PK
        text name
        text country
        text currency
        text timezone
        text locale
        text date_format
        timestamptz delete_after
    }
    USERS {
        uuid id PK
        text email UK
        text password_hash
        timestamptz disabled_at
    }
    MEMBERSHIPS {
        uuid user_id PK, FK
        uuid organization_id PK, FK
        text role
    }
    SESSIONS {
        uuid id PK
        uuid user_id FK
        uuid active_organization_id FK
        text access_token_hash UK
        text csrf_token_hash
        timestamptz access_expires_at
        timestamptz absolute_expires_at
        timestamptz mfa_verified_at
        timestamptz reauthenticated_at
        timestamptz revoked_at
        inet created_ip
        text user_agent
    }
    REFRESH_TOKENS {
        uuid id PK
        uuid session_id FK
        text token_hash UK
        timestamptz expires_at
        timestamptz used_at
    }
    MFA_METHODS {
        uuid user_id PK, FK
        bytea encrypted_secret
        bigint last_used_step
    }
    RECOVERY_CODES {
        uuid id PK
        uuid user_id FK
        text code_hash
        timestamptz used_at
    }
    LOGIN_CHALLENGES {
        uuid id PK
        uuid user_id FK
        text token_hash UK
        timestamptz expires_at
    }
```

Roles are Owner, Manager and Viewer, stored as `owner`, `manager`, `viewer`. A refresh token's `expires_at` is the 7-day idle limit; `absolute_expires_at` is the 30-day maximum. `last_used_step` stops a TOTP code being used twice. `login_attempts` supports brute-force protection.

**Organization settings** are configurable for later expansion. For now database constraints accept only `IN`, `INR`, `Asia/Kolkata`, `en-IN` and `DD/MM/YYYY`. No currency conversion or multi-currency logic is built.

## Audit and security records

Two tables, because a failed login for an unknown email has no organization.

```mermaid
erDiagram
    AUDIT_LOGS {
        uuid id PK
        timestamptz occurred_at
        uuid organization_id
        text actor_type
        uuid actor_user_id
        uuid session_id
        uuid request_id
        inet source_ip
        text action
        text outcome
        text target_type
        uuid target_id
        jsonb metadata
        text payload_hash
    }
    SECURITY_EVENTS {
        uuid id PK
        timestamptz occurred_at
        text event_type
        uuid user_id
        uuid session_id
        uuid request_id
        inet source_ip
        jsonb metadata
    }
```

| Rule | Detail |
|---|---|
| `AUDIT_LOGS` | Actions inside one organization. `actor_type` is `user`, `worker`, `workflow` or `system` |
| `SECURITY_EVENTS` | Login failures, token reuse, MFA failures, denied access, rejected tool calls. Not visible to tenants |
| No foreign keys | Records must survive deletion of sessions, users and organizations |
| `source_ip` | Audit: only for login, MFA, role or member change, deletion, export and approval. Security events: always |
| `metadata` | An allowlist of keys per action, for example old and new role. Unknown keys are rejected |
| `payload_hash` | SHA-256 showing which approved payload ran. The payload stays in `approval_requests` |
| Never stored | Passwords, tokens, cookies, MFA codes, prompts, answers, cell values, business payloads, email addresses |
| Append only | No role the application uses can `UPDATE` or `TRUNCATE`. Only the maintenance role deletes expired rows |

This stops the application rewriting history. It is not proof against a database administrator; hash-chaining or external log shipping would be needed for that.

## Business data

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ DATASETS : owns
    ORGANIZATIONS ||--o{ PRODUCTS : sells
    ORGANIZATIONS ||--o{ SUPPLIERS : buys_from
    ORGANIZATIONS ||--o{ CUSTOMERS : serves
    SUPPLIERS ||--o{ PRODUCTS : supplies
    DATASETS ||--o{ SALES_RECORDS : contains
    DATASETS ||--o{ INVENTORY_SNAPSHOTS : contains
    DATASETS ||--o{ INGESTION_ERRORS : reports
    PRODUCTS ||--o{ SALES_RECORDS : appears_in
    PRODUCTS ||--o{ INVENTORY_SNAPSHOTS : stocked_as
    CUSTOMERS ||--o{ SALES_RECORDS : buys

    DATASETS {
        uuid id PK
        uuid organization_id FK
        uuid uploaded_by
        text kind
        text status
        text storage_key
        text checksum
        int row_count
        timestamptz file_purged_at
    }
    PRODUCTS {
        uuid id PK
        uuid organization_id FK
        uuid supplier_id FK
        text sku
        text name
        text category
        int lead_time_days
    }
    SUPPLIERS {
        uuid id PK
        uuid organization_id FK
        text name
        int default_lead_time_days
    }
    CUSTOMERS {
        uuid id PK
        uuid organization_id FK
        text customer_code
    }
    SALES_RECORDS {
        uuid id PK
        uuid organization_id FK
        uuid dataset_id FK
        uuid product_id FK
        uuid customer_id FK
        date sold_on
        numeric quantity
        numeric unit_price
        numeric total_amount
        text order_ref
    }
    INVENTORY_SNAPSHOTS {
        uuid id PK
        uuid organization_id FK
        uuid dataset_id FK
        uuid product_id FK
        date as_of
        numeric quantity_on_hand
    }
    INGESTION_ERRORS {
        uuid id PK
        uuid organization_id FK
        uuid dataset_id FK
        int row_number
        text column_name
        text message
    }
```

`INGESTION_ERRORS` stores what was wrong, not the cell's value.

## Forecasting, documents, agents and monitoring

**Built in Phase 7:** `documents` (with `min_role`; the file itself is not kept), `document_chunks` (text and vector), `conversations` and `messages`, all under Row-Level Security. Conversation policies require the organization and the user. Expired conversations are removed by `purge_expired_conversations()`, the one `SECURITY DEFINER` function, so no `nexus_maintenance` role was needed for this.

**Built in Phase 6:** one table, `ml_models` (version, method, data period and fingerprint, scores, saved model), under Row-Level Security. `nexus_app` may read and insert, and update only the saved model, to empty old ones. Predictions are computed when asked, so `forecast_runs`, `forecast_points` and `reorder_suggestions` below are not built.

```mermaid
erDiagram
    FORECAST_RUNS ||--o{ FORECAST_POINTS : produces
    FORECAST_RUNS ||--o{ REORDER_SUGGESTIONS : produces
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : split_into
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ AGENT_RUNS : triggers
    AGENT_RUNS ||--o{ AGENT_STEPS : records
    AGENT_RUNS ||--o{ APPROVAL_REQUESTS : raises
    APPROVAL_REQUESTS ||--o| PURCHASE_ORDER_DRAFTS : authorizes
    AGENT_RUNS ||--o{ AI_CALL_LOGS : generates

    FORECAST_RUNS {
        uuid id PK
        uuid organization_id FK
        text status
        text model_name
        numeric error_score
        numeric baseline_error_score
    }
    FORECAST_POINTS {
        uuid organization_id FK
        uuid forecast_run_id FK
        uuid product_id FK
        date target_date
        numeric predicted_quantity
    }
    REORDER_SUGGESTIONS {
        uuid id PK
        uuid organization_id FK
        uuid product_id FK
        numeric suggested_quantity
        jsonb calculation
    }
    DOCUMENTS {
        uuid id PK
        uuid organization_id FK
        text title
        text status
        text storage_key
    }
    DOCUMENT_CHUNKS {
        uuid id PK
        uuid organization_id FK
        uuid document_id FK
        text content
        int page_number
        vector embedding
    }
    CONVERSATIONS {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
    }
    MESSAGES {
        uuid id PK
        uuid organization_id FK
        uuid conversation_id FK
        text content
    }
    AGENT_RUNS {
        uuid id PK
        uuid organization_id FK
        uuid requested_by
        uuid conversation_id FK
        text thread_id UK
        text status
    }
    AGENT_STEPS {
        uuid id PK
        uuid organization_id FK
        uuid agent_run_id FK
        text agent_name
        text tool_name
        text outcome
    }
    APPROVAL_REQUESTS {
        uuid id PK
        uuid organization_id FK
        text action_type
        jsonb payload
        text payload_hash
        text status
        uuid requested_by
        uuid decided_by
        timestamptz expires_at
    }
    PURCHASE_ORDER_DRAFTS {
        uuid id PK
        uuid organization_id FK
        uuid approval_request_id UK
        jsonb lines
    }
    AI_CALL_LOGS {
        uuid id PK
        uuid organization_id FK
        text model
        int latency_ms
        text outcome
    }
```

Also, all with `organization_id`: `reports`, `workflows`, `message_feedback` and `jobs` (type, IDs in payload, status, attempts, locked_by, locked_until, finished_at, last_error_code). `AI_CALL_LOGS` holds no prompt or answer text.

`conversation_id` on an agent run becomes empty when the conversation expires. The run and its approval records remain. A purchase order draft keeps its approval ID without a foreign key, so purging a year-old approval does not remove the draft.

LangGraph's checkpointer creates its own tables. We then add `organization_id` and Row-Level Security to them (see the [security architecture](SECURITY_ARCHITECTURE.md), section 7).

## Tenant isolation in the database

1. **Row-Level Security** on every tenant table: the policy compares `organization_id` with a setting, and no setting means no rows.
2. **Separate roles.** Application roles own nothing and cannot bypass RLS. No application role is granted `TRUNCATE`, which RLS does not cover.
3. **Composite foreign keys.** `products` has `UNIQUE (organization_id, id)` and children reference both columns. A sales row cannot point at another organization's product. The same pattern applies to datasets, suppliers, customers and documents.
4. **Unique constraints include `organization_id`,** because constraint checks bypass RLS.

### Database roles

| Role | Used by | RLS |
|---|---|---|
| `nexus_migrator` | Alembic, checkpointer setup | Owns tables. `FORCE` applies policies to it too |
| `nexus_auth` | Authentication module only, separate connection pool | Subject to RLS |
| `nexus_app` | All other API code | Subject to RLS |
| `nexus_worker` | Worker process | Subject to RLS, plus the job queue policy |
| `nexus_maintenance` | Retention, deletion and restore replay | Subject to RLS, sets one organization at a time |
| `nexus_backup` | Backup job only | `BYPASSRLS`, `SELECT` only. `pg_dump` needs this to copy every row |

### Tables with special rules

R = read, I = insert, U = update, D = delete. "Current" means the organization in the transaction setting. A dash means no access.

| Table | RLS | auth | app | worker | maintenance | Why it differs |
|---|---|---|---|---|---|---|
| `organizations` | Yes | R own memberships, I at registration | R and U current | R current | R all, D | The row ID is the organization ID, and organizations are listed before one is chosen |
| `memberships` | Yes | R by current user, I at registration | R/I/U/D current | R current | D | Login needs a user's memberships before an organization is set |
| `users` | Yes | R/I/U all | R `id`, `email` of current members | - | D | A user can belong to several organizations |
| `sessions`, `refresh_tokens`, `mfa_methods`, `recovery_codes`, `login_challenges`, `login_attempts` | **No** | R/I/U/D | - | - | D expired | No organization. Protected by grants instead |
| `security_events` | **No** | R/I | I | I | D expired | Often has no organization |
| `audit_logs` | Yes | I | R/I current | I current | D expired, all organizations | Append only, and must be purged after an organization is gone |
| `ml_models` | Yes | - | R/I current, U saved model only | - | D | An experiment record is not rewritten |
| `jobs` | Yes | - | R/I current | R all, U status columns, I current | D old | The worker must find work before it knows the organization |
| Checkpoint tables | Yes | - | R/I/U/D current | - | R/D current | Library tables to which we add the column and policy |
| `checkpoint_migrations`, `alembic_version` | No | - | - | - | - | Migrator only, no tenant data |
| `applied_deletions` | No | - | R/I | - | R/I/D | Ledger sequence numbers only, no tenant data |

Who may read the audit log (Owner) is checked by the service. RLS only limits it to one organization.

### How the worker claims jobs without broad access

```sql
CREATE POLICY worker_see_queue ON jobs FOR SELECT TO nexus_worker USING (true);
CREATE POLICY worker_claim     ON jobs FOR UPDATE TO nexus_worker USING (true) WITH CHECK (true);
GRANT SELECT ON jobs TO nexus_worker;
GRANT UPDATE (status, attempts, locked_by, locked_until, finished_at, last_error_code) ON jobs TO nexus_worker;
```

- The worker can see job rows of all organizations. They contain IDs, type and status only.
- It cannot change a job's organization or payload. Inserting requires the current organization.
- With no organization set, it sees **zero** business rows.
- It takes `organization_id` from the claimed row, sets it, then works. A payload ID belonging to someone else finds nothing.

Limit: a fully compromised worker could set any organization's ID itself. Narrow grants stop bugs, not a takeover. A `SECURITY DEFINER` claim function is an alternative that hides even the queue rows.

### How tests prove it

| Test | Proves |
|---|---|
| ST-09 | Every table with `organization_id`, including checkpoint tables, has RLS enabled and forced |
| ST-26 | For every role, table and operation above: allowed works, everything else is refused |
| ST-27 | Worker sees no business rows without context and cannot alter a job's organization or payload |

A new table that is not listed in the test matrix fails the build.

## Key design choices

**Fixed sales and inventory tables, not one table per uploaded file.** Users map their columns to our fields. Charts, forecasts and agent tools then work for every customer. The cost is that unusual columns are ignored.

**Original files are kept only 7 days.** They may contain personal data in columns we do not import. Re-importing after that needs a new upload.

**Avoiding double counting.** The same file (checksum) is rejected per organization. For different files with overlapping dates, the user is warned and chooses whether to replace the older dataset.

**Only `ready` datasets are counted.** Half-finished or failed imports never appear in charts.

**Reorder suggestions store their calculation,** so the user can see why a number was suggested.

## Indexes (starting set)

- Indexes on tenant tables start with `organization_id`, which also keeps RLS fast.
- `sales_records (organization_id, sold_on)` and `(organization_id, product_id, sold_on)`
- `products (organization_id, sku)` unique
- `jobs (status, created_at)`
- Vector search: start **without** an approximate index. Exact search is accurate and fast enough for a few thousand chunks. Approximate indexes such as HNSW filter after searching and can return too few rows for one tenant. Add one when measurements call for it (HNSW on the `vector` type supports up to 2,000 dimensions).

## Initial reorder rule

```
demand_during_lead_time = sum of forecast over lead_time_days
safety_stock            = agreed buffer (days of average demand)
suggested_quantity      = max(0, demand_during_lead_time + safety_stock - quantity_on_hand)
```

Simple and explainable. It ignores stock already on order and minimum order sizes, which is a known limitation.
