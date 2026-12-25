"""Reads one PDF and prints its pages as JSON. Run as a separate, short-lived process.

A PDF is hostile input to a complex parser. Here a crash, an endless loop or a huge
allocation ends this process, not the server.
"""

import json
import logging
import sys

from pypdf import PdfReader

MEMORY_LIMIT = 1024**3


def read(path: str, max_pages: int, max_characters: int) -> dict:
    reader = PdfReader(path)
    if reader.is_encrypted:
        return {"error": "The PDF is password protected. Upload a copy without a password."}
    if len(reader.pages) > max_pages:
        return {"error": f"The PDF has more than {max_pages} pages."}
    pages, total = [], 0
    for page in reader.pages:
        text = page.extract_text() or ""
        total += len(text)
        if total > max_characters:
            return {"error": "The document holds too much text. Split it into parts."}
        pages.append(text)
    return {"pages": pages}


def main() -> None:
    logging.disable(logging.CRITICAL)  # The parser's messages can quote the document
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    except ImportError:  # Windows has no such limit
        pass
    try:
        result = read(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
    except Exception:  # A damaged file can fail in any way
        result = {"error": "The PDF is damaged and cannot be read."}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
