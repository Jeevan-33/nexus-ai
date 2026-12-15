"""The repository check itself must catch what it claims to catch."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from check_tracked_files import problems_in  # noqa: E402


# Values are assembled at run time so that this file does not trip the check
@pytest.mark.parametrize(
    ("path", "text"),
    [
        (".env", ""),
        ("frontend/.env.local", ""),
        ("backend/sales.csv", ""),
        ("notes.md", "contact: someone@" + "company.co.in"),
        ("notes.md", "call 98765" + "43210"),
        ("notes.md", "ABCDE" + "1234F"),
    ],
)
def test_problem_is_reported(path: str, text: str) -> None:
    assert problems_in(path, text)


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("backend/.env.example", "NEXUS_ENVIRONMENT=development"),
        ("sample-data/sales.csv", "sku,quantity"),
        ("notes.md", "owner@example.com uses @vitejs/plugin-react"),
    ],
)
def test_safe_content_passes(path: str, text: str) -> None:
    assert problems_in(path, text) == []
