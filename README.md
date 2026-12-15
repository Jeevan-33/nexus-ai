# NEXUS AI

Autonomous Business Intelligence and Operations Platform.

**Status:** Phase 1 (development foundation). A landing page and a health check run locally. There are no accounts, database or AI features yet.

## Quick start

Needs Python 3.12, Node.js 24 and Git. Docker is needed for the security scans and the commit hook.

```powershell
py -3.12 scripts/tasks.py setup
py -3.12 scripts/tasks.py backend    # terminal 1
py -3.12 scripts/tasks.py frontend   # terminal 2
```

Open http://127.0.0.1:5173. Run all checks with `py -3.12 scripts/tasks.py check`. See the [development guide](docs/DEVELOPMENT_GUIDE.md).

## Documents

- [Project overview](docs/PROJECT_OVERVIEW.md)
- [Requirements](docs/REQUIREMENTS.md)
- [System architecture](docs/SYSTEM_ARCHITECTURE.md)
- [Database design](docs/DATABASE_DESIGN.md)
- [API design](docs/API_DESIGN.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)
- [Decisions and risks](docs/DECISIONS.md)
- [Security architecture](docs/SECURITY_ARCHITECTURE.md)
- [Threat model](docs/THREAT_MODEL.md)
- [Data privacy policy (draft)](docs/DATA_PRIVACY_POLICY.md)
- [Security test plan](docs/SECURITY_TEST_PLAN.md)
- [Dataset strategy](docs/DATASET_STRATEGY.md)

Most security controls are designed, not yet implemented. The [test plan](docs/SECURITY_TEST_PLAN.md) shows which ones have been tested. The repository is private for now and holds no real data.
