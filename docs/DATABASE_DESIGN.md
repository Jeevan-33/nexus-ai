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
    ORGANIZATIONS ||--o{ AUDIT_LOGS : records

    ORGANIZATIONS {
        uuid id PK
        text name
        text currency
        text timezone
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
        text access_token_hash
        timestamptz access_expires_at
        timestamptz expires_at
        timestamptz revoked_at
    }
    REFRESH_TOKENS {
        uuid id PK
        uuid session_id FK
        text token_hash UK
        timestamptz used_at
    }
    MFA_METHODS {
        uuid user_id PK, FK
        bytea encrypted_secret
    }
    RECOVERY_CODES {
        uuid id PK
        uuid user_id FK
        text code_hash
        timestamptz used_at
    }
    AUDIT_LOGS {
        uuid id PK
        uuid organization_id FK
        uuid user_id
        text action
        uuid target_id
        timestamptz occurred_at
    }
```

A `login_attempts` table supports brute-force protection.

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
        text status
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

Also: `reports` and `jobs` (type, IDs in payload, status, attempts, locked_until), both with `organization_id`. `AI_CALL_LOGS` holds no prompt or answer text.

LangGraph's checkpointer creates and manages its own tables, **without** `organization_id`. Alembic ignores them. Access is controlled through `agent_runs` (see the security architecture, section 7).

## Tenant isolation in the database

1. **Row-Level Security** on every tenant table: policy compares `organization_id` with a transaction-local setting, and no setting means no rows.
2. **Separate roles.** The application role owns nothing and cannot bypass RLS.
3. **Composite foreign keys.** `products` has `UNIQUE (organization_id, id)` and children reference both columns. A sales row cannot point at another organization's product. The same pattern applies to datasets, suppliers, customers and documents.
4. **Unique constraints include `organization_id`,** because constraint checks bypass RLS.
5. **Special cases:** `memberships` and `organizations` also allow a user to list their own memberships before choosing one. `jobs` lets the worker role see the queue. `users`, `sessions`, `refresh_tokens`, MFA tables and `login_attempts` are identity tables used only by the authentication service.
6. **Audit log:** the application role has `INSERT` and `SELECT` only.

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
