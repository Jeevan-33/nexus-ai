"""Fail if Git holds, or is about to hold, data files, .env files or personal data (ST-32)."""

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DATA_SUFFIXES = {
    ".csv", ".tsv", ".xlsx", ".xls", ".parquet", ".sql", ".dump", ".db", ".sqlite",
    ".pem", ".key", ".pfx",
}  # fmt: skip
LOCK_FILES = {"package-lock.json", "requirements.txt", "requirements-dev.txt"}
SAFE_EMAIL_DOMAINS = re.compile(r"(^|\.)(example\.(com|org|net)|test|invalid)$", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,})")
PERSONAL_DATA = {
    "Indian mobile number": re.compile(r"(?<![\w.])(?:\+91[\s-]?)?[6-9]\d{9}(?![\w.])"),
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
}


def problems_in(path: str, text: str) -> list[str]:
    """Return what is wrong with one file. Matched values are not printed."""
    name = PurePosixPath(path).name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return [f"{path}: environment file"]
    if PurePosixPath(path).suffix.lower() in DATA_SUFFIXES and not path.startswith("sample-data/"):
        return [f"{path}: data or key file outside sample-data/"]
    if name in LOCK_FILES:
        return []

    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        if any(not SAFE_EMAIL_DOMAINS.search(m.group(1)) for m in EMAIL.finditer(line)):
            found.append(f"{path}:{number}: email address")
        found += [
            f"{path}:{number}: {label}" for label, rx in PERSONAL_DATA.items() if rx.search(line)
        ]
    return found


def main() -> int:
    # Tracked files plus new files that are not ignored
    # Fixed command, no shell, no outside input
    listing = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode()

    found = []
    for path in filter(None, listing.split("\0")):
        file = ROOT / path
        if file.is_file():
            found += problems_in(path, file.read_text(encoding="utf-8", errors="ignore"))

    for problem in found:
        print(problem)
    print(f"Tracked file check: {len(found)} problem(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
