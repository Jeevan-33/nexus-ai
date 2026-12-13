# API Design

Initial design. FastAPI will generate interactive documentation at `/docs` once endpoints exist.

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

| Status | Meaning |
|---|---|
| 200, 201, 202 | OK, created, accepted for later processing |
| 401, 403 | Not logged in, not allowed |
| 404, 409 | Not found, conflicts with current state |
| 413, 422 | File too large, invalid input |
| 429, 503 | Too many requests, a dependency is unavailable |

## Endpoints by phase

| Phase | Method and path | Purpose |
|---|---|---|
| 1 | `GET /health`, `GET /health/ready` | Is the app running, is the database reachable (no `/api/v1` prefix) |
| 2 | `POST /auth/register`, `/auth/login`, `/auth/logout` | Accounts |
| 2 | `GET /auth/me` | Current user, organization and role |
| 2 | `POST /auth/refresh` | Rotate the refresh token, issue a new access token |
| 2 | `GET /auth/sessions`, `DELETE /auth/sessions/{id}` | See and revoke sessions |
| 2 | `POST /auth/mfa/setup`, `/auth/mfa/verify`, `/auth/mfa/disable` | Multi-factor authentication |
| 2 | `GET /audit-logs` | Owner only |
| 2 | `GET /suppliers`, `POST /suppliers`, `PATCH /suppliers/{id}` | Suppliers |
| 3 | `POST /datasets` | Upload, returns preview and suggested mapping |
| 3 | `POST /datasets/{id}/import` | Validate and import with a mapping |
| 3 | `GET /datasets`, `GET /datasets/{id}`, `GET /datasets/{id}/errors`, `DELETE /datasets/{id}` | Manage datasets |
| 4 | `GET /analytics/summary`, `/analytics/sales-trend`, `/analytics/top-products`, `/analytics/inventory` | Dashboard data (`?from=&to=`) |
| 5 | `POST /reports`, `GET /reports`, `GET /reports/{id}` | Business reports |
| 6 | `POST /forecasts`, `GET /forecasts/{id}`, `GET /forecasts/{id}/reorder-suggestions` | Forecasting |
| 7 | `POST /documents`, `GET /documents`, `DELETE /documents/{id}` | Documents |
| 7 | `POST /documents/ask` | Question answered with citations |
| 8 | `POST /conversations`, `POST /conversations/{id}/messages`, `GET /agent-runs/{id}` | Agent chat |
| 8 | `GET /approvals`, `POST /approvals/{id}/approve`, `POST /approvals/{id}/reject` | Human approval |
| 9 | `GET /workflows`, `POST /workflows`, `PATCH /workflows/{id}` | Automation |
| 10 | `GET /monitoring/ai`, `POST /messages/{id}/feedback` | AI reliability |

Approving an already decided request returns `409`, so a double click cannot run an action twice.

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
