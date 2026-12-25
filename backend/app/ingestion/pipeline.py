"""Extract -> Transform -> Validate -> Load, one chunk of rows at a time.

Memory use is one chunk (CHUNK_ROWS rows), however large the file is allowed to be.
The caller supplies the Loader, which writes inside a transaction. If this raises
Rejected, the caller rolls that transaction back, so a rejected file imports nothing.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.ingestion.columns import HeaderProblem, map_headers
from app.ingestion.extract import FileProblem, read_rows
from app.ingestion.load import Loader
from app.ingestion.validate import RowProblem, Validator

CHUNK_ROWS = 10_000
MAX_PROBLEMS = 100  # Enough to fix a file. Stops a hostile file producing a huge report


@dataclass
class Outcome:
    rows_total: int = 0
    rows_imported: int = 0
    rows_duplicate: int = 0
    date_from: date | None = None
    date_to: date | None = None


class Rejected(Exception):
    def __init__(self, problems: list[RowProblem], rows_total: int = 0) -> None:
        super().__init__("rejected")
        self.problems = problems
        self.rows_total = rows_total


def file_problem(message: str, rows_total: int = 0) -> Rejected:
    return Rejected([RowProblem(None, None, message)], rows_total)


def run(
    path: Path,
    file_format: str,
    kind: str,
    loader: Loader,
    max_rows: int,
    max_columns: int,
    keep_repeats: bool = False,
) -> Outcome:
    outcome = Outcome()
    problems: list[RowProblem] = []
    try:
        rows = read_rows(path, file_format, max_rows, max_columns)
        header, header_number = None, 0
        for number, row in enumerate(rows, start=1):
            if any(row):
                header, header_number = row, number
                break
        if header is None:
            raise file_problem("The file is empty.")
        try:
            positions = map_headers(header, kind)
        except HeaderProblem as problem:
            raise file_problem(str(problem)) from None

        validator = Validator(kind, keep_repeats=keep_repeats)
        batch: list[tuple[int, list[str]]] = []

        def flush() -> None:
            if not batch:
                return
            result = validator.process(batch, positions, len(header))
            batch.clear()
            problems.extend(result.problems)
            outcome.rows_duplicate += result.duplicates
            # Once something is wrong the transaction will be rolled back, so stop writing
            if not problems:
                loader.add(result.records)
            if len(problems) >= MAX_PROBLEMS:
                raise Rejected(problems[:MAX_PROBLEMS], outcome.rows_total)

        for number, row in enumerate(rows, start=header_number + 1):
            if not any(row):
                continue  # A blank line is not a record
            outcome.rows_total += 1
            if outcome.rows_total > max_rows:
                raise file_problem(f"The file has more than {max_rows} rows.", outcome.rows_total)
            batch.append((number, row))
            if len(batch) >= CHUNK_ROWS:
                flush()
        flush()
    except FileProblem as problem:
        raise file_problem(str(problem), outcome.rows_total) from None

    if outcome.rows_total == 0:
        raise file_problem("The file has a header but no data rows.")
    if problems:
        raise Rejected(problems, outcome.rows_total)

    outcome.rows_imported = loader.imported
    outcome.date_from, outcome.date_to = loader.first, loader.last
    return outcome
