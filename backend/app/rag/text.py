"""Cleaning extracted text and cutting it into overlapping passages."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

CHUNK_CHARACTERS = 1200  # About 300 tokens, well inside an embedding model's input
OVERLAP_CHARACTERS = 200
REPEATED_SHARE = 0.6  # A line on this share of pages is a header or footer
EDGE_LINES = 1  # Only the very first and last line: deeper risks removing real text


def _key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())  # "Page 3" and "Page 4" are the same


def clean(pages: list[str]) -> list[str]:
    """Normalise characters, drop headers and footers, and rejoin wrapped lines."""
    lines = []
    for page in pages:
        page = unicodedata.normalize("NFKC", page).replace("\r\n", "\n").replace("\r", "\n")
        # Control and invisible formatting characters, which can hide text from a reader
        page = "".join(c for c in page if c in "\n\t" or unicodedata.category(c)[0] != "C")
        lines.append([re.sub(r"[ \t]+", " ", line).strip() for line in page.split("\n")])

    repeated: set[str] = set()
    if len(lines) >= 3:
        edges = Counter()
        for page in lines:
            filled = [line for line in page if line]
            edges.update({_key(x) for x in filled[:EDGE_LINES] + filled[-EDGE_LINES:]})
        repeated = {k for k, n in edges.items() if n >= max(3, REPEATED_SHARE * len(lines))}

    result = []
    for page in lines:
        text = "\n".join(line for line in page if not line or _key(line) not in repeated)
        text = re.sub(r"(\w)-\n(?=[a-z])", r"\1", text)  # A word split at the line end
        paragraphs = []
        for block in re.split(r"\n{2,}", text):
            # A wrapped line continues the sentence. A list item or heading does not
            block = re.sub(r"\n(?!\s*(?:[-*•#|]|\d+[.)]\s))", " ", block.strip())
            if block:
                paragraphs.append(block)
        result.append("\n\n".join(paragraphs))
    return result


@dataclass(frozen=True)
class Chunk:
    position: int
    page: int | None  # None for a text file, which has no pages
    text: str


def _units(page: str, size: int) -> list[str]:
    """Sentences and lines. One longer than a chunk is cut between words."""
    units = []
    for unit in re.split(r"(?<=[.!?])\s+|\n+", page):
        unit = unit.strip()
        while len(unit) > size:
            cut = unit.rfind(" ", 0, size + 1)
            cut = cut if cut > 0 else size
            units.append(unit[:cut].strip())
            unit = unit[cut:].strip()
        if unit:
            units.append(unit)
    return units


def split(
    pages: list[str],
    paged: bool,
    size: int = CHUNK_CHARACTERS,
    overlap: int = OVERLAP_CHARACTERS,
) -> list[Chunk]:
    """Whole sentences up to `size`, repeating the last ones in the next chunk.

    A chunk never crosses a page, so that its page number is exact.
    """
    if not 0 <= overlap < size:
        raise ValueError("overlap must be smaller than the chunk size")
    chunks: list[Chunk] = []
    for number, page in enumerate(pages, start=1):
        current: list[str] = []
        fresh = False  # Holds something the previous chunk did not
        for unit in _units(page, size):
            if current and len(" ".join([*current, unit])) > size:
                chunks.append(Chunk(len(chunks), number if paged else None, " ".join(current)))
                tail: list[str] = []
                for previous in reversed(current):
                    carried = " ".join([previous, *tail])
                    if len(carried) > overlap or len(f"{carried} {unit}") > size:
                        break
                    tail.insert(0, previous)
                current, fresh = tail, False
            current.append(unit)
            fresh = True
        if current and fresh:
            chunks.append(Chunk(len(chunks), number if paged else None, " ".join(current)))
    return chunks
