# Development Guide

## Requirements

| Tool | Version | Why |
|---|---|---|
| Python | 3.12 (`.python-version`) | Backend and developer scripts |
| Node.js | 24 (`frontend/.nvmrc`), with npm | Frontend |
| Git | any recent | Version control |
| Docker Desktop | with Compose v2.22 or newer | PostgreSQL, secret and code scanning |

## First-time setup

```powershell
py -3.12 scripts/tasks.py setup
```

On Linux or macOS use `python3.12`. Setup creates `backend/.venv`, installs both sets of dependencies from their lock files, creates `backend/.env` if missing, generates any missing secrets into it, and tells Git to run the hooks in `.githooks`.

## Daily commands

The `scripts/tasks.py` commands find the virtual environment themselves, so any Python 3.12 can start them. Activating it is not needed.

| Command | What it does |
|---|---|
| `py -3.12 scripts/tasks.py backend` | Starts PostgreSQL, applies migrations, serves the API on http://127.0.0.1:8010 |
| `py -3.12 scripts/tasks.py db` | PostgreSQL only, on 127.0.0.1:5433 |
| `py -3.12 scripts/tasks.py migrate` | Apply database migrations |
| `py -3.12 scripts/tasks.py smoke` | Walk through sign-in, roles and isolation against the running API |
| `py -3.12 scripts/tasks.py frontend` | App on http://127.0.0.1:5173 |
| `py -3.12 scripts/tasks.py check` | Ruff, pytest, Prettier, ESLint, Vitest, type check and build, tracked file check |
| `py -3.12 scripts/tasks.py audit` | Known vulnerabilities in dependencies (`pip-audit`, `npm audit`) |
| `py -3.12 scripts/tasks.py scan` | Secrets in Git history (gitleaks) and static analysis (Semgrep). Needs Docker |
| `py -3.12 scripts/tasks.py lock` | Regenerate the Python lock files after editing a `.in` file |

Run the backend and frontend in two terminals. Stop each with `Ctrl+C`. Check the API with:

```powershell
curl.exe http://127.0.0.1:8010/health
```

Interactive API docs are at http://127.0.0.1:8010/docs when `NEXUS_ENVIRONMENT=development`. That page loads its script and styles from a public CDN, which is one reason it is off everywhere else.

Frontend-only commands, run inside `frontend/`: `npm run format` (rewrite files), `npm run lint`, `npm test`, `npm run build`.

## Logs

The backend writes one JSON object per line. Each request gets one line with its ID, method, route pattern, status and duration. Bodies, query strings, headers and exception messages are never logged. To trace a failed request, search for the `X-Request-ID` value from its response.

## Backend layout

| Folder in `backend/app` | Holds |
|---|---|
| `api` | Routers and dependencies. `api/v1` is the versioned API |
| `models`, `db` | SQLAlchemy tables, connections and tenant context |
| `security` | Password hashing, tokens, roles |
| `schemas` | Pydantic request and response shapes |
| `services` | Business rules, with no knowledge of HTTP |
| `core` | Settings, errors, logging, middleware |

## With Docker instead

```powershell
docker compose --env-file backend/.env up --build --watch
docker compose --env-file backend/.env down
```

Same two addresses. `--watch` copies source changes into the containers. Stop the native servers first, because both use the same ports. Native is lighter on memory.

## Configuration files

| File | Role |
|---|---|
| `.python-version`, `frontend/.nvmrc` | Versions used by CI and version managers |
| `.gitignore` | Keeps secrets, data files and build output out of Git |
| `.gitattributes` | Same line endings everywhere, so hooks and containers work |
| `backend/pyproject.toml` | Ruff (lint and format) and pytest settings |
| `backend/requirements.in`, `requirements-dev.in` | Dependencies we ask for |
| `backend/requirements.txt`, `requirements-dev.txt` | Lock files: exact versions and hashes. Generated, do not edit |
| `backend/.env.example` | Template for `backend/.env` |
| `frontend/package.json` | Dependencies and npm commands |
| `frontend/package-lock.json` | npm lock file |
| `frontend/vite.config.ts` | Dev server, proxy to the API, test settings |
| `frontend/tsconfig*.json` | Strict TypeScript: `app` for browser code, `node` for the Vite config |
| `frontend/eslint.config.js` | Lint rules for TypeScript and React |
| `frontend/.prettierrc.json`, `.prettierignore` | Formatting |
| `frontend/.env.example` | Optional override of the API address |
| `docker-compose.yml`, `*/Dockerfile`, `*/.dockerignore` | Development containers |
| `.githooks/pre-commit` | Blocks commits containing secrets or data files |
| `.github/workflows/ci.yml` | Runs setup, check, audit and scan on GitHub |
| `.github/dependabot.yml` | Weekly dependency update pull requests |

## Configuration values

| Variable | Default | Meaning |
|---|---|---|
| `NEXUS_ENVIRONMENT` | `production` | `development` turns on `/docs`. The default is the safe one |
| `NEXUS_ALLOWED_HOSTS` | `["localhost","127.0.0.1"]` | Host names the API answers to |
| `NEXUS_CORS_ORIGINS` | Vite's two addresses in development, none in production | Browser origins that may call the API directly. `*` is refused |
| `NEXUS_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `NEXUS_MAX_REQUEST_BYTES` | `1048576` | Larger request bodies get 413 |
| `NEXUS_JWT_SECRET` | none, required | Signs access tokens, at least 32 characters |
| `NEXUS_DB_*_PASSWORD` | none, required | One per database role, generated by `setup` |
| `NEXUS_DB_HOST`, `NEXUS_DB_PORT` | `127.0.0.1`, `5433` | Where PostgreSQL is |
| `NEXUS_BACKEND_URL` | `http://127.0.0.1:8010` | Where Vite forwards API calls |

## Changing the database

Edit the model, then create and review a migration:

```powershell
cd backend
.venv\Scripts\python.exe -m alembic revision --autogenerate -m "what changed"
```

Autogenerate does **not** write Row-Level Security policies or grants. A new table needs both added by hand, and an entry in `tests/test_tenancy.py`, or the tests fail.

Tests use their own database, `nexus_test`, and erase it.

## Choices made

- **Port 8010**, not 8000, because 8000 was already in use on the development machine.
- **TypeScript 6.0**, not 7: `typescript-eslint` does not support 7 yet.
- **Proxy first, CORS as well:** the frontend calls the API through Vite's proxy, so the browser sees one address. CORS also lets a local page call port 8010 directly. Production allows no other origin unless one is configured.
- **`uv` only to write lock files:** its output covers Windows and Linux. Installing still uses `pip`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Use Python 3.12` | `py -3.12 ...`; `py -0p` lists installed versions |
| Port 5173 or 8010 in use | Stop the other server or `docker compose down` |
| Database password rejected | The database volume was created with other secrets. `docker compose --env-file backend/.env down -v` **deletes all local data**, then start again |
| Commit blocked, Docker error | Start Docker Desktop. The hook fails closed |
| Page says the server is unavailable | Start the backend and reload |
