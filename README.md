# NEXUS AI

Autonomous Business Intelligence and Operations Platform.

**Status:** ingestion and analytics. The app has accounts, three roles, organization isolation and an audit log on PostgreSQL, CSV and Excel upload with replace and delete, returns, sales and inventory charts, and CSV and Excel exports. There are no AI features yet, and only synthetic data belongs in it.

## Quick start

Needs Python 3.12, Node.js 24, Git and Docker (for PostgreSQL, the security scans and the commit hook).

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
- [Data pipeline and upload guide](docs/DATA_PIPELINE.md)
- [Machine learning engine](docs/MACHINE_LEARNING.md)
- [Knowledge assistant](docs/KNOWLEDGE_ASSISTANT.md)

Most security controls are designed, not yet implemented. The [test plan](docs/SECURITY_TEST_PLAN.md) shows which ones have been tested. The repository is private for now and holds no real data.
