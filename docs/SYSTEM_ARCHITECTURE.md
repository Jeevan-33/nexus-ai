# System Architecture

Security controls are summarized here and detailed in [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md).

## The big picture

```mermaid
flowchart LR
    U([User in browser])
    subgraph EDGE["Public edge"]
        RP["TLS reverse proxy<br/>React frontend"]
    end
    subgraph BE["Backend: one FastAPI application"]
        API["API layer<br/>routes, validation, rate limits"]
        AUTH["Authentication and authorization<br/>session, organization, role"]
        SVC["Service layer<br/>business rules, permission checks"]
        ANA["Analytics<br/>SQL and Python"]
        RAG["RAG engine"]
        AG["Agents<br/>LangGraph"]
        TOOLS["Tool gateway<br/>allowlist and approval"]
    end
    W["Worker process<br/>imports, forecasting, embeddings"]
    subgraph PRIV["Private network"]
        DB[("PostgreSQL + pgvector<br/>Row-Level Security")]
        FS[["File storage<br/>per organization"]]
        OL["Ollama<br/>local only, cloud off"]
    end
    LG[["Deletion ledger<br/>separate storage"]]

    U -->|HTTPS| RP --> API --> AUTH --> SVC
    SVC --> ANA --> DB
    SVC --> RAG --> DB
    SVC --> AG --> TOOLS --> SVC
    SVC --> DB
    SVC --> FS
    RAG --> OL
    AG --> OL
    AG -->|encrypted checkpoints, RLS| DB
    SVC -->|record deletions first| LG
    W -->|claims jobs, then tenant context| DB
    W --> FS
    W --> OL
```

In development there is no reverse proxy: Vite serves the frontend and forwards API calls, and every port is bound to `127.0.0.1`.

## A "modular monolith"

The backend is **one application** split into clear modules, not many small services.

- **Why:** one thing to run, debug and deploy. Function calls instead of network calls. It fits one developer and a 12 GB laptop.
- **Alternative:** microservices. They allow independent scaling and teams, but add network failures, deployment complexity and distributed data problems we do not have.
- **Keeping the door open:** modules talk through service functions, so one could be extracted when real scaling or operational needs justify it.
- **The worker** is the same code started as a second process, not a separate service.

## Layers and their jobs

| Layer | Job | Must not |
|---|---|---|
| Frontend | Show data, collect input, format INR and dates, handle loading and errors | Make security decisions or calculate business numbers |
| API (routes) | Parse and validate requests, authenticate, return status codes | Contain business rules |
| Services | Business rules, transactions, role checks, tenant scoping | Know about HTTP |
| Data access (SQLAlchemy) | Talk to PostgreSQL, set tenant context per transaction | Decide who is allowed |
| Database | Enforce integrity and Row-Level Security | Trust that the application filtered correctly |

Example: the reorder rule lives in a service, so the web page and the agent use the same tested function.

Planned layout. Phase 1 created `api`, `core` and `schemas` in the backend and `api`, `pages` and `types` in the frontend. Each other folder is added with its first file:

```
nexus-ai/
  backend/app/{api,core,db,models,schemas,services,security,analytics,ml,rag,agents,worker}
  backend/tests/
  frontend/src/{pages,components,features,api,types}
  docs/
  scripts/
  docker-compose.yml
```

## How the parts communicate

| From | To | How |
|---|---|---|
| Frontend | Backend | HTTPS + JSON. Short-lived access token in a header, refresh token in a protected cookie. Uploads use multipart |
| Backend | PostgreSQL | SQLAlchemy over TCP (TLS if on another host), least-privilege role |
| Backend | ML engine | Python function calls, run inside the worker |
| Backend | RAG engine | Python calls. RAG calls Ollama locally and searches pgvector |
| Agents | Business data | Only through registered tools that call services |
| API | Worker | A row in the `jobs` table. No Redis needed at first |

## Flow 0: every request

```mermaid
sequenceDiagram
    participant F as Frontend
    participant A as API
    participant D as PostgreSQL
    F->>A: Request + access token
    A->>D: Is the session active? What is the membership and role?
    A->>A: Is this role allowed to do this?
    A->>D: BEGIN, set_config organization (this transaction only)
    A->>D: Query (RLS filters rows)
    A->>D: COMMIT
    A-->>F: Response
```

Any step that fails stops the request.

## Flow 1: uploading a sales file

```mermaid
sequenceDiagram
    actor U as User
    participant F as Frontend
    participant A as API
    participant S as Dataset service
    participant D as PostgreSQL
    U->>F: Choose sales.csv
    F->>A: POST /api/v1/datasets
    A->>A: Check session, role, size, type, rate limit
    A->>S: Save under the organization folder and read header
    S->>D: Insert dataset, status "uploaded"
    A-->>F: Preview rows and suggested column mapping
    U->>F: Confirm mapping
    F->>A: POST /api/v1/datasets/{id}/import
    A->>S: Validate every row
    alt All rows valid
        S->>D: Insert rows and set "ready" in one transaction
        S->>D: Audit entry
        A-->>F: Success with row count
    else Some rows invalid
        S->>D: Save errors and set "failed", insert no sales rows
        A-->>F: Errors by row number and column
    end
```

In the MVP the import runs inside the request (files are capped at 10 MB). It moves to the worker if measurements show that is too slow. The original file is deleted 7 days after import.

## Flow 2: forecasting (background job)

1. API checks the role, inserts a `forecast_runs` row and a `jobs` row, then replies `202 Accepted`.
2. The worker claims the job using `SELECT ... FOR UPDATE SKIP LOCKED`, so two workers never take the same one, and sets the tenant context from the job.
3. It loads daily sales per product with Pandas, then tests a baseline and XGBoost on the most recent weeks, which the model did not train on.
4. It keeps whichever is more accurate, and saves predictions and error scores.
5. The frontend polls the run status and draws the chart.

Why test against a baseline: if "same as last week" beats the complex model, the complex model is not worth using. Products with too little history get the baseline and a visible warning.

## Flow 3: asking about documents (RAG)

```mermaid
flowchart LR
    subgraph Indexing["Once, at upload (worker)"]
        A["Document"] --> V["Check type and size"] --> B["Extract text with limits"] --> C["Split into chunks"] --> E["Embed each chunk"] --> F[("Store with organization_id")]
    end
    subgraph Asking["Each question"]
        Q["Question"] --> Z["Authorize"] --> QE["Embed question"] --> S["Closest chunks<br/>under RLS"] --> P["Prompt: question +<br/>chunks marked as data"] --> L["LLM"] --> K["Verify citations,<br/>sanitize output"] --> R["Answer"]
    end
    F --> S
```

If no chunk is relevant enough, the answer is "I could not find this in your documents" instead of a guess.

## Flow 4: multiple agents with human approval

```mermaid
flowchart TD
    Q["User question"] --> SUP["Coordinator agent<br/>picks a specialist"]
    SUP --> SA["Sales analyst<br/>read sales tools"]
    SUP --> IN["Inventory and forecast<br/>read tools, propose order"]
    SUP --> DOC["Document assistant<br/>search documents only"]
    SA --> G["Tool gateway<br/>role + agent allowlist + validation"]
    IN --> G
    DOC --> G
    G -->|read| SVC["Services"]
    G -->|sensitive| AP["Approval request<br/>graph pauses"]
    AP -->|approved by Owner or Manager| EX["Execute stored payload once"]
```

The specialists share one local model and run one at a time. Each gets only its own tools. The document assistant, which reads the riskiest text, has no tool that changes anything.

```mermaid
sequenceDiagram
    actor U as Owner or Manager
    participant A as API
    participant G as LangGraph
    participant D as PostgreSQL
    G->>D: Save approval request and checkpoint
    Note over G: interrupt() pauses the graph
    A-->>U: Approval needed (exact payload shown)
    U->>A: Approve
    A->>A: Check role, expiry and payload hash
    A->>D: Change pending to approved, record who and when
    A->>G: Open tenant-scoped checkpointer and resume, thread id from the database
    G->>D: Create purchase order draft (once only)
    A-->>U: Done
```

Important LangGraph behaviour: on resume, the node containing `interrupt()` **runs again from its start**. So the real action goes in a separate node after the pause, and it carries an idempotency key (a unique ID that makes repeating it harmless).

## LLM usage rules

- **Code calculates, the model explains.** The model interprets the request, selects an authorized tool and describes verified results.
- Default development model: `llama3.2:3b` (already installed), behind a small interface and a local-model allowlist.
- Set the context length explicitly. Ollama's default is 4k tokens on GPUs under 24 GB, and overflowing text gets cut off.
- Ask for JSON matching a schema, then validate it with Pydantic. Retry a limited number of times, then fail clearly.
- Embeddings need a separate model (planned: `nomic-embed-text`), to be pulled in Phase 7.

## When something breaks

| Failure | Behaviour |
|---|---|
| Missing tenant context or permission check error | Refuse (no rows, 403) |
| Ollama down or slow | Time out, show "AI unavailable". Numbers still shown |
| LLM returns invalid JSON or unknown tool | Reject, retry with a limit, then stop |
| Agent loops | Maximum step count per run |
| Database down | API returns 503, health check fails |
| Worker crashes mid-job | Job lease expires, job is retried up to a limit |
| Bad CSV | Nothing imported, errors listed |
