# API Design

Initial design. In development, FastAPI serves interactive documentation at `/docs`.

## Rules

- Base path `/api/v1`. JSON in and out, except file uploads (multipart).
- Requests carry a short-lived access token (`Authorization: Bearer`). The refresh token is an HttpOnly cookie used only by `/auth/refresh` and `/auth/logout`, which also require a CSRF header.
- Every endpoint declares the role it needs. Undeclared means refused.
- Dates are ISO 8601, timestamps UTC, money a decimal string in INR (`"125000.00"`).
- The organization comes from the session, **never** from a request field.
- Another organization's resource returns `404`, so its existence is not revealed.
- Lists are paginated: `?limit=50&offset=0`.
- Slow operations return `202 Accepted` with an ID to check.

## Error format

```json
{
  "error": {
    "code": "validation_error",
    "message": "Column 'quantity' must be a number.",
    "details": [{ "row": 14, "column": "quantity" }],
    "request_id": "3f2c..."
  }
}
```

Every response has an `X-Request-ID` header, matching `request_id` in errors and in the logs. For invalid input, `details` lists `field` (such as `body.quantity`) and `message`, at most 20 entries. Rejected values are never sent back. The one exception to this format is a refused `Host` header, which gets a plain text 400.

| Status | Meaning |
|---|---|
| 200, 201, 202 | OK, created, accepted for later processing |
| 401, 403 | Not logged in, not allowed |
| 404, 405, 409 | Not found, wrong method, conflicts with current state |
| 413, 422 | File too large, invalid input |
| 429, 503 | Too many requests, a dependency is unavailable |
| 500 | Unexpected error. No internal detail is returned |

## Endpoints by phase

Built so far: health, everything marked 2b except the MFA and re-authentication endpoints, the three supplier endpoints and the four member endpoints. `/health/ready` checks the database. The member endpoints came early so that roles can be used: an admin sets the first password, no email is sent, and a removed person's address cannot be added again yet.

"Role" is the minimum role. Admin includes Analyst, and Analyst includes Viewer. "Public" needs no login. "Cookie" uses the refresh cookie and CSRF header. "Re-auth" means password and MFA again. Paths are under `/api/v1` except health.

| Phase | Method and path | Role | Purpose |
|---|---|---|---|
| 1 | `GET /health`, `GET /health/ready` | Public | App running, ready to serve |
| 2b | `POST /auth/register`, `POST /auth/login` | Public | Accounts |
| 2b | `POST /auth/mfa/challenge` | Public, with login challenge | Second step of login |
| 2b | `POST /auth/refresh`, `POST /auth/logout` | Cookie | Rotate tokens, end session |
| 2b | `GET /auth/me`, `GET /auth/sessions`, `DELETE /auth/sessions/{id}` | Viewer, own only | Profile and sessions |
| 2b | `POST /auth/password`, `POST /auth/reauthenticate` | Viewer, own only | Change password, step up |
| 2b | `POST /auth/mfa/setup`, `/auth/mfa/verify`, `/auth/mfa/disable` | Viewer, own only (disable: Re-auth) | Multi-factor authentication |
| 2b | `GET /organization` | Viewer | Settings |
| 2b | `PATCH /organization` | Admin | Change settings |
| 2b | `GET /audit-logs` | Admin | Audit log |
| 3 | `GET /suppliers` | Viewer | Suppliers |
| 3 | `POST /suppliers`, `PATCH /suppliers/{id}` | Analyst | Manage suppliers |
| 3 | `POST /datasets`, `POST /datasets/{id}/import` | Analyst | Upload and import |
| 3 | `GET /datasets`, `GET /datasets/{id}` | Viewer | List datasets |
| 3 | `GET /datasets/{id}/errors` | Analyst | Import errors |
| 3 | `DELETE /datasets/{id}` | Analyst, Re-auth | Delete dataset |
| 4 | `GET /analytics/summary`, `/analytics/sales-trend`, `/analytics/top-products`, `/analytics/inventory` | Viewer | Dashboard data (`?from=&to=`) |
| 5 | `POST /reports` | Analyst | Create report |
| 5 | `GET /reports`, `GET /reports/{id}` | Viewer | Read reports |
| 6 | `POST /ml/models` | Analyst | Train a model |
| 6 | `GET /ml/models`, `GET /ml/models/{id}` | Viewer | Experiments and versions |
| 6 | `GET /ml/forecasts/sales`, `/ml/forecasts/demand`, `/ml/inventory-risk`, `/ml/anomalies` | Viewer | Predictions, see [machine learning](MACHINE_LEARNING.md) |
| 7 | `POST /documents`, `PATCH /documents/{id}`, `POST /documents/{id}/reindex` | Analyst | Add, restrict, reindex |
| 7 | `GET /documents` | Viewer | List documents |
| 7 | `DELETE /documents/{id}` | Analyst, Re-auth | Delete document |
| 7 | `POST /assistant/questions`, `GET /assistant/status` | Viewer | Cited answer |
| 7 | `GET /assistant/conversations`, `GET`, `DELETE /assistant/conversations/{id}` | Viewer, own only | History, see [knowledge assistant](KNOWLEDGE_ASSISTANT.md) |
| 8 | `POST /conversations`, `POST /conversations/{id}/messages`, `DELETE /conversations/{id}`, `GET /agent-runs/{id}` | Viewer, own only | Agent chat |
| 8 | `GET /approvals`, `POST /approvals/{id}/approve`, `POST /approvals/{id}/reject` | Analyst | Human approval |
| 9 | `GET /workflows`, `POST /workflows`, `PATCH /workflows/{id}` | Analyst | Automation |
| 10 | `GET /monitoring/ai` | Admin | AI reliability |
| 10 | `POST /messages/{id}/feedback` | Viewer, own only | Feedback |
| 11 | `GET /members`, `POST /members`, `PATCH /members/{id}`, `DELETE /members/{id}` | Admin (changes: Re-auth) | Manage members |
| 11 | `POST /organization/export` | Admin, Re-auth | Export data |
| 11 | `POST /organization/deletion`, `DELETE /organization/deletion` | Admin, Re-auth | Request or cancel deletion |

Approving an already decided request returns `409`, so a double click cannot run an action twice. No endpoint accepts a thread ID, checkpoint ID or organization ID.

## Example

```http
POST /api/v1/datasets/8d1e/import
Content-Type: application/json

{
  "mapping": { "sold_on": "Date", "sku": "Item Code", "quantity": "Qty", "unit_price": "Rate" },
  "date_format": "DD/MM/YYYY"
}
```

```json
{ "id": "8d1e", "status": "ready", "row_count": 4210 }
```

`date_format` describes the uploaded file and defaults to `DD/MM/YYYY`. It is explicit because `03/04/2026` can mean two different days. API fields themselves are always ISO 8601.
