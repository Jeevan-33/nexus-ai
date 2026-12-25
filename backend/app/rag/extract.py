"""From an uploaded file to the text of its pages."""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
TEXT_FORMATS = {".txt": "txt", ".md": "md", ".markdown": "md"}
# The worker gets no secrets: only what Python needs to start
KEPT_ENVIRONMENT = ("SYSTEMROOT", "PATH", "TEMP", "TMP")


class DocumentProblem(Exception):
    """Why a file cannot be used. The message is shown to the person who sent it."""


def detect_format(path: Path, name: str) -> str:
    """A PDF is known by its first bytes. Text files by their extension and content."""
    with path.open("rb") as file:
        start = file.read(1024)
    if start.startswith(b"%PDF-"):
        return "pdf"
    suffix = Path(name).suffix.lower()
    if suffix in TEXT_FORMATS and b"\x00" not in start:
        return TEXT_FORMATS[suffix]
    raise DocumentProblem("Upload a PDF, a text file (.txt) or a Markdown file (.md).")


def extract(
    path: Path, file_format: str, max_pages: int, max_characters: int, timeout: int
) -> list[str]:
    """One string per page. A text file is one page."""
    if file_format != "pdf":
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            raise DocumentProblem("The text file is not UTF-8. Save it as UTF-8.") from None
        if "\x00" in text:
            raise DocumentProblem("The file is not a text file.")
        if len(text) > max_characters:
            raise DocumentProblem("The document holds too much text. Split it into parts.")
        return [text]

    command = [
        sys.executable, "-m", "app.rag.pdf_worker",
        str(path), str(max_pages), str(max_characters),
    ]  # fmt: skip
    environment = {k: os.environ[k] for k in KEPT_ENVIRONMENT if k in os.environ}
    try:
        # Fixed program, no shell. The path is one we made ourselves
        done = subprocess.run(  # noqa: S603
            command, cwd=BACKEND_DIR, env=environment, capture_output=True, timeout=timeout,
            check=True,
        )  # fmt: skip
        result = json.loads(done.stdout)
    except subprocess.TimeoutExpired:
        raise DocumentProblem("The PDF took too long to read.") from None
    except (subprocess.CalledProcessError, ValueError):
        raise DocumentProblem("The PDF is damaged and cannot be read.") from None
    if "error" in result:
        raise DocumentProblem(result["error"])
    return result["pages"]
