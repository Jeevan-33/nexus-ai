"""Developer commands. Run as: python scripts/tasks.py <command>"""

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
VENV = BACKEND / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

PYTHON_VERSION = (3, 12)
NODE_MAJOR = "24"
GITLEAKS_IMAGE = "ghcr.io/gitleaks/gitleaks:v8.30.1"
SEMGREP_IMAGE = "semgrep/semgrep:1.189.0"

ENV_FILE = BACKEND / ".env"
# Generated on each machine, never committed
SECRETS = (
    "NEXUS_JWT_SECRET",
    "NEXUS_DB_SUPERUSER_PASSWORD",
    "NEXUS_DB_MIGRATOR_PASSWORD",
    "NEXUS_DB_APP_PASSWORD",
    "NEXUS_DB_AUTH_PASSWORD",
)


def tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        sys.exit(f"'{name}' was not found on PATH.")
    return path


def run(command: list, cwd: Path = ROOT) -> bool:
    command = [str(part) for part in command]
    print(f"\n> ({cwd.name}) {' '.join([Path(command[0]).stem, *command[1:]])}", flush=True)
    # Fixed commands, no shell, no outside input
    return subprocess.run(command, cwd=cwd, check=False).returncode == 0  # noqa: S603


def venv_python() -> Path:
    if not VENV_PYTHON.exists():
        sys.exit("No virtual environment. Run: python scripts/tasks.py setup")
    return VENV_PYTHON


def require(ok: bool) -> None:
    if not ok:
        sys.exit(1)


def ensure_env() -> None:
    """Create backend/.env and add any secret it lacks. Existing values are kept."""
    if not ENV_FILE.exists():
        shutil.copyfile(BACKEND / ".env.example", ENV_FILE)
        print("Created backend/.env from the example")
    text = ENV_FILE.read_text(encoding="utf-8")
    present = {line.split("=")[0].strip() for line in text.splitlines()}
    missing = [name for name in SECRETS if name not in present]
    if missing:
        lines = "".join(f"{name}={secrets.token_urlsafe(32)}\n" for name in missing)
        separator = "" if text.endswith("\n") else "\n"
        with ENV_FILE.open("a", encoding="utf-8") as file:
            file.write(separator + lines)
        print(f"Added to backend/.env: {', '.join(missing)}")


def db() -> None:
    """Start PostgreSQL on 127.0.0.1 and wait until it is ready."""
    ensure_env()
    compose = [tool("docker"), "compose", "--env-file", ENV_FILE]
    require(run([*compose, "up", "-d", "--build", "--wait", "db"]))
    # For a database volume made before the extension was needed. Does nothing otherwise
    sql = "CREATE EXTENSION IF NOT EXISTS vector"
    for name in ("nexus", "nexus_test"):
        psql = ["exec", "-T", "db", "psql", "-q", "-U", "postgres", "-d", name, "-c", sql]
        require(run([*compose, *psql]))


def migrate() -> None:
    """Bring the database schema up to date."""
    require(run([venv_python(), "-m", "alembic", "upgrade", "head"], BACKEND))


def smoke() -> None:
    """Walk through sign-in, roles and tenant isolation against a running backend."""
    require(run([sys.executable, "scripts/smoke_auth.py"]))


def setup() -> None:
    if sys.version_info[:2] != PYTHON_VERSION:
        sys.exit("Use Python 3.12 (on Windows: py -3.12 scripts/tasks.py setup)")
    command = [tool("node"), "--version"]
    node = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603
    if not node.stdout.startswith(f"v{NODE_MAJOR}."):
        sys.exit(f"Use Node.js {NODE_MAJOR}, found {node.stdout.strip()}")

    if not VENV_PYTHON.exists():
        require(run([sys.executable, "-m", "venv", VENV]))
    pip_install = [VENV_PYTHON, "-m", "pip", "install", "--require-hashes"]
    require(run([*pip_install, "-r", "requirements-dev.txt"], BACKEND))
    require(run([tool("npm"), "ci"], FRONTEND))

    ensure_env()
    require(run([tool("git"), "config", "core.hooksPath", ".githooks"]))


def backend() -> None:
    db()
    migrate()
    command = [venv_python(), "-m", "uvicorn", "app.main:create_app", "--factory"]
    # Watch our own code only. Watching .venv restarts the server for no reason
    command += ["--reload", "--reload-dir", "app"]
    run([*command, "--host", "127.0.0.1", "--port", "8010"], BACKEND)


def frontend() -> None:
    run([tool("npm"), "run", "dev"], FRONTEND)


def retention() -> None:
    """Remove conversations idle for 90 days. The running server also does this daily."""
    db()
    require(run([venv_python(), "-m", "app.maintenance"], BACKEND))


def evaluate() -> None:
    """Score the knowledge assistant with the real Ollama models."""
    db()
    require(run([venv_python(), "-m", "pytest", "-q", "-s", "tests/eval_rag.py"], BACKEND))


def check() -> None:
    python, npm = venv_python(), tool("npm")
    db()  # the backend tests use a real PostgreSQL
    steps = [
        ([python, "-m", "ruff", "check", ".", "../scripts"], BACKEND),
        ([python, "-m", "ruff", "format", "--check", ".", "../scripts"], BACKEND),
        ([python, "-m", "pytest", "-q"], BACKEND),
        ([npm, "run", "format:check"], FRONTEND),
        ([npm, "run", "lint"], FRONTEND),
        ([npm, "test"], FRONTEND),
        ([npm, "run", "build"], FRONTEND),
        ([python, "scripts/check_tracked_files.py"], ROOT),
    ]
    failed = [" ".join(map(str, c[1:])) for c, cwd in steps if not run(c, cwd)]
    print("\nAll checks passed" if not failed else f"\nFAILED: {failed}")
    require(not failed)


def audit() -> None:
    python_ok = run(
        [venv_python(), "-m", "pip_audit", "--require-hashes", "-r", "requirements-dev.txt"],
        BACKEND,
    )
    node_ok = run([tool("npm"), "audit", "--audit-level=high"], FRONTEND)
    require(python_ok and node_ok)


def gitleaks(*args: str) -> bool:
    mount = f"{ROOT}:/repo:ro"
    return run(
        [tool("docker"), "run", "--rm", "-v", mount, GITLEAKS_IMAGE, *args, "--redact", "/repo"]
    )


def scan() -> None:
    """Secrets in the whole history, then static analysis of the code."""
    secrets_ok = gitleaks("git")
    semgrep = [tool("docker"), "run", "--rm", "-v", f"{ROOT}:/src:ro", SEMGREP_IMAGE]
    rules = ["p/python", "p/typescript", "p/react", "p/dockerfile", "p/github-actions"]
    configs = [arg for rule in rules for arg in ("--config", rule)]
    code_ok = run([*semgrep, "semgrep", "scan", *configs, "--metrics=off", "--error", "/src"])
    require(secrets_ok and code_ok)


def precommit() -> None:
    files_ok = run([sys.executable, "scripts/check_tracked_files.py"])
    secrets_ok = gitleaks("git", "--pre-commit", "--staged")
    require(files_ok and secrets_ok)


def lock() -> None:
    """Regenerate the hashed lock files for every operating system."""
    compile_ = [venv_python(), "-m", "uv", "pip", "compile", "--universal", "--generate-hashes"]
    compile_ += ["--python-version", "3.12", "--quiet"]
    require(run([*compile_, "requirements.in", "-o", "requirements.txt"], BACKEND))
    dev = ["requirements-dev.in", "-c", "requirements.txt", "-o", "requirements-dev.txt"]
    require(run([*compile_, *dev], BACKEND))


COMMANDS = {
    f.__name__: f
    for f in (
        setup,
        db,
        migrate,
        backend,
        frontend,
        smoke,
        retention,
        evaluate,
        check,
        audit,
        scan,
        precommit,
        lock,
    )  # fmt: skip
}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    try:
        COMMANDS[parser.parse_args().command]()
    except KeyboardInterrupt:
        pass
