"""Extract: turn an uploaded file into rows of text, without trusting it.

The type comes from the file's bytes, never its name. Rows are produced one at a time,
so a large file is never held in memory. Every failure is a FileProblem with a message
that holds nothing from the file itself.
"""

import csv
import zipfile
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from xml.parsers import expat

from defusedxml import ElementTree

from app.core.logging import logger

MAX_CELL_LENGTH = 1000
SNIFF_BYTES = 8192
# Typical sheets are far smaller. A zip bomb expands by a factor of thousands
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_ZIP_ENTRIES = 200
# openpyxl keeps every part except the sheets in memory, at several times its size
MAX_HELD_BYTES = 10 * 1024 * 1024
# A sheet is read a row at a time, so one enormous row is held whole
MAX_ROW_ELEMENTS = 50_000
MAX_ROW_TEXT = 1024 * 1024
WORKSHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
BLANK_ROWS_ALLOWED = 1000
DELIMITERS = ",;\t"

# The csv module raises on a field above this, which we turn into a clear message
csv.field_size_limit(MAX_CELL_LENGTH + 1)


class FileProblem(Exception):
    """The whole file is unusable. The message is safe to show and holds no file content."""


def detect_format(path: Path) -> str:
    """Return 'csv' or 'xlsx', or raise FileProblem."""
    with path.open("rb") as file:
        head = file.read(SNIFF_BYTES)
    if head.startswith(b"PK\x03\x04"):
        return "xlsx"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        raise FileProblem("Old Excel (.xls) files are not supported. Save as .xlsx or .csv.")
    if head.startswith(b"%PDF") or head.startswith(b"MZ") or head.startswith(b"\x7fELF"):
        raise FileProblem("This is not a CSV or Excel file.")
    if b"\x00" in head:
        raise FileProblem("This is not a text file. Upload a UTF-8 CSV or an .xlsx file.")
    try:
        head.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        # A multi-byte character may be cut by the 8 KiB boundary
        if error.start < len(head) - 4:
            raise FileProblem("The file is not valid UTF-8. Save the CSV as UTF-8.") from None
    return "csv"


def read_rows(path: Path, file_format: str, max_rows: int, max_columns: int) -> Iterator[list[str]]:
    """Yield the header, then each data row. Rows are lists of stripped text."""
    reader = _csv_rows if file_format == "csv" else _xlsx_rows
    scanned = 0
    try:
        for row in reader(path, max_columns):
            scanned += 1
            if scanned > max_rows + 1 + BLANK_ROWS_ALLOWED:
                raise FileProblem(f"The file has more than {max_rows} rows.")
            yield row
    except FileProblem:
        raise
    except UnicodeDecodeError:
        raise FileProblem("The file is not valid UTF-8. Save the CSV as UTF-8.") from None
    except csv.Error:
        raise FileProblem(
            "The CSV could not be read: a cell is too long or the quoting is broken."
        ) from None
    except Exception:
        # Corrupt zip, broken XML, a refused XML trick, anything unexpected: never a crash.
        # The log gets the kind of error and where, never its text, which may quote the file
        logger.warning("unreadable_file", exc_info=True)
        raise FileProblem("The file could not be read. It may be damaged.") from None


def _guess_delimiter(first_line: str) -> str:
    counts = {d: first_line.count(d) for d in DELIMITERS}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def _csv_rows(path: Path, max_columns: int) -> Iterator[list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        first_line = file.readline()
        file.seek(0)
        reader = csv.reader(file, delimiter=_guess_delimiter(first_line), strict=True)
        for row in reader:
            if len(row) > max_columns and any(cell.strip() for cell in row[max_columns:]):
                raise FileProblem(f"The file has more than {max_columns} columns.")
            yield [cell.strip() for cell in row[:max_columns]]


def _check_zip(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_ENTRIES:
            raise FileProblem("The Excel file has an unusual structure.")
        if sum(entry.file_size for entry in entries) > MAX_UNCOMPRESSED_BYTES:
            raise FileProblem("The Excel file expands to too much data.")
        if any("vbaproject" in entry.filename.lower() for entry in entries):
            raise FileProblem("Excel files with macros are not accepted.")
        if "xl/workbook.xml" not in {entry.filename for entry in entries}:
            raise FileProblem("This is not an Excel workbook.")
        _check_memory(archive, entries)


def _check_memory(archive: zipfile.ZipFile, entries: list[zipfile.ZipInfo]) -> None:
    """Refuse a workbook that would take far more memory to read than its size suggests."""
    manifest = archive.getinfo("[Content_Types].xml")
    if manifest.file_size > MAX_ROW_TEXT:
        raise FileProblem("The Excel file has an unusual structure.")
    declared: dict[str, set[str]] = {}
    for item in ElementTree.fromstring(archive.read(manifest)):
        if item.tag.endswith("}Override"):
            name = item.get("PartName", "").lstrip("/")
            declared.setdefault(name, set()).add(item.get("ContentType", ""))
    # Only a part that is a sheet and nothing else is streamed
    sheets = [
        entry
        for entry in entries
        if entry.filename.startswith("xl/worksheets/")
        and declared.get(entry.filename) == {WORKSHEET}
    ]
    if sum(e.file_size for e in entries) - sum(e.file_size for e in sheets) > MAX_HELD_BYTES:
        raise FileProblem("The Excel file holds too much text or formatting. Save it as CSV.")
    for sheet in sheets:
        _check_rows(archive, sheet)


def _check_rows(archive: zipfile.ZipFile, sheet: zipfile.ZipInfo) -> None:
    """Stream the XML once, counting what piles up before each row ends."""
    depth = elements = text = 0

    def start(_name: str, _attributes: dict) -> None:
        nonlocal depth, elements
        depth += 1
        elements += 1
        if elements > MAX_ROW_ELEMENTS:
            raise FileProblem("A row in the Excel file is far too large.")

    def end(name: str) -> None:
        nonlocal depth, elements, text
        # worksheet > sheetData > row. A row nested deeper does not count as one ending
        if depth == 3 and name.rsplit(":", 1)[-1] == "row":
            elements = text = 0
        depth -= 1

    def characters(data: str) -> None:
        nonlocal text
        text += len(data)
        if text > MAX_ROW_TEXT:
            raise FileProblem("A row in the Excel file is far too large.")

    def doctype(*_args: object) -> None:
        # Excel never writes one. It is how entity expansion attacks begin
        raise FileProblem("The file could not be read. It may be damaged.")

    parser = expat.ParserCreate()
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler, parser.StartDoctypeDeclHandler = characters, doctype
    with archive.open(sheet) as stream:
        parser.ParseFile(stream)


def _text(value: object) -> str:
    """One Excel cell as text, in the same shapes a CSV would have."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return (
            value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat()
        )
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        # 15 significant digits is what Excel itself shows, so 0.1 + 0.2 reads as 0.3
        return format(Decimal(format(value, ".15g")), "f")
    return str(value).strip()


def _xlsx_rows(path: Path, max_columns: int) -> Iterator[list[str]]:
    _check_zip(path)
    # An open file, not a path: openpyxl refuses names that do not end in .xlsx
    with path.open("rb") as handle:
        yield from _sheet_rows(handle, max_columns)


def _sheet_rows(handle, max_columns: int) -> Iterator[list[str]]:
    from openpyxl import load_workbook

    # read_only streams the sheet. data_only reads stored results and never evaluates a formula
    workbook = load_workbook(handle, read_only=True, data_only=True, keep_links=False)
    try:
        if not workbook.worksheets:
            raise FileProblem("The workbook has no sheets.")
        sheet = workbook.worksheets[0]  # Only the first sheet is read
        # One column more than allowed, so an over-wide sheet is noticed but never read in full
        for values in sheet.iter_rows(max_col=max_columns + 1, values_only=True):
            row = [_text(value) for value in values]
            if len(row) > max_columns and row[max_columns]:
                raise FileProblem(f"The file has more than {max_columns} columns.")
            row = row[:max_columns]
            while row and not row[-1]:
                row.pop()  # The sheet pads every row to full width
            yield row
    finally:
        workbook.close()
