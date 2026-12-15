# Development Guide

## Requirements

| Tool | Version | Why |
|---|---|---|
| Python | 3.12 (`.python-version`) | Backend and developer scripts |
| Node.js | 24 (`frontend/.nvmrc`), with npm | Frontend |
| Git | any recent | Version control |
| Docker Desktop | with Compose v2.22 or newer | Secret and code scanning. Optional for running the app |

## First-time setup

```powershell
py -3.12 scripts/tasks.py setup
```

On Linux or macOS use `python3.12`. Setup creates `backend/.venv`, installs both sets of dependencies from their lock files, creates `backend/.env` if missing, and tells Git to run the hooks in `.githooks`.

## Daily commands

The `scripts/tasks.py` commands find the virtual environment themselves, so any Python 3.12 can start them. Activating it is not needed.

| Command | What it does |
|---|---|
| `py -3.12 scripts/tasks.py backend` | API on http://127.0.0.1:8010, restarts on change |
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

## With Docker instead

```powershell
docker compose up --build --watch
docker compose down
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
| `NEXUS_BACKEND_URL` | `http://127.0.0.1:8010` | Where Vite forwards API calls |

## Choices made

- **Port 8010**, not 8000, because 8000 was already in use on the development machine.
- **TypeScript 6.0**, not 7: `typescript-eslint` does not support 7 yet.
- **Proxy instead of CORS:** the browser sees one address, so the API allows no other origins.
- **`uv` only to write lock files:** its output covers Windows and Linux. Installing still uses `pip`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Use Python 3.12` | `py -3.12 ...`; `py -0p` lists installed versions |
| Port 5173 or 8010 in use | Stop the other server or `docker compose down` |
| Commit blocked, Docker error | Start Docker Desktop. The hook fails closed |
| Page says the server is unavailable | Start the backend and reload |
