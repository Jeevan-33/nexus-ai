"""Transform and validate: clean one chunk of rows with pandas, and say what is wrong.

Rows arrive as text. Each column is checked as a whole (vectorized). A problem records the
row number, the fixed column name and a fixed message, never the cell's value.
Bad rows are reported, not repaired: guessing what a figure "should" be would make the
analytics untrustworthy.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import date, timedelta, timezone
from datetime import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from app.ingestion.columns import KINDS

EARLIEST = date(2000, 1, 1)
IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving time
DEFAULT_CATEGORY = "Uncategorized"
CONTROL = r"[\x00-\x1f\x7f]"
# Digits, with no commas, western grouping (125,000) or Indian grouping (1,25,000)
NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3}|[0-9]+)(?:\.[0-9]+)?"
ISO_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?)?"
DAY_FIRST_DATE = r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}"
CENT = Decimal("0.01")

# Largest values accepted. Anything above is far more likely a typo than a real figure
MAX_QUANTITY = 1_000_000
MAX_STOCK = 10_000_000
MAX_PRICE = 10_000_000
MAX_TOTAL = 1_000_000_000

# ASCII digits only: \d would also accept digits from other scripts
# Fixed messages. None of them includes text from the file
REQUIRED = "is required"
NOT_DATE = "is not a valid date (use YYYY-MM-DD or DD/MM/YYYY)"
FUTURE = "is in the future"
TOO_OLD = "is before the year 2000"
NOT_NUMBER = "is not a valid number"
NEGATIVE = "must not be negative"
SIGN = "must have the same sign as the quantity"
ZERO = "must be greater than zero"
TOO_BIG = "is too large"
DECIMALS = "has too many decimal places"
CONTROL_CHARS = "contains control characters"
TOO_LONG = "is too long"
CONFLICT = "conflicts with an earlier row for the same date and product"
EXTRA_CELLS = "has more cells than the header row"


@dataclass(frozen=True)
class RowProblem:
    row: int | None  # None: the problem is with the whole file
    column: str | None
    message: str


@dataclass
class ChunkResult:
    records: list[dict] = field(default_factory=list)
    problems: list[RowProblem] = field(default_factory=list)
    rows_read: int = 0
    duplicates: int = 0


def today_in_india() -> date:
    return dt.now(IST).date()


def digest(*parts: object) -> bytes:
    """A fingerprint of some values. 12.50 and 12.5 are the same number, so they match."""
    text = (format(p.normalize(), "f") if isinstance(p, Decimal) else str(p) for p in parts)
    return hashlib.blake2b("\x1f".join(text).encode(), digest_size=16).digest()


class Validator:
    """Holds what must be remembered between chunks: the rows already seen."""

    def __init__(self, kind: str, today: date | None = None, keep_repeats: bool = False) -> None:
        self.kind = kind
        self.keep_repeats = keep_repeats
        self.fields = [item.name for item in KINDS[kind]]
        self.required = {item.name for item in KINDS[kind] if item.required}
        self.today = today or today_in_india()
        self.seen_rows: set[bytes] = set()
        self.seen_keys: set[bytes] = set()

    def process(
        self, rows: list[tuple[int, list[str]]], positions: dict[int, str], width: int
    ) -> ChunkResult:
        """`rows` are (row number in the file, cells). `positions` maps cell index to a column."""
        result = ChunkResult(rows_read=len(rows))
        data: dict[str, list[str]] = {name: [] for name in self.fields}
        numbers: list[int] = []
        for number, cells in rows:
            if any(cells[width:]):
                result.problems.append(RowProblem(number, None, "The row " + EXTRA_CELLS))
                continue
            numbers.append(number)
            by_name = {name: cells[i] if i < len(cells) else "" for i, name in positions.items()}
            for name in self.fields:
                data[name].append(by_name.get(name, ""))
        if not numbers:
            return result

        frame = pd.DataFrame(data, dtype=str)
        frame.insert(0, "row_number", numbers)
        checks = _Checks(frame, result.problems, self.today)
        for name in self.fields:
            if name in ("sku", "product_name", "category", "order_ref"):
                checks.text(name, self.required, {"sku": 64, "product_name": 200}.get(name))
        if self.kind == "sales":
            checks.date("sold_on")
            # A negative quantity is a return
            checks.number("quantity", MAX_QUANTITY, 3, required=True, zero=False, signed=True)
            checks.number("unit_price", MAX_PRICE, 2, required=True)
            checks.number("total_amount", MAX_TOTAL, 2, required=False, signed=True)
            checks.totals(MAX_TOTAL)
        else:
            checks.date("as_of")
            checks.number("quantity_on_hand", MAX_STOCK, 3, required=True)
            checks.number("unit_cost", MAX_PRICE, 2, required=False)
            checks.number("reorder_level", MAX_STOCK, 3, required=False)

        good = frame[~checks.bad]
        self._collect(good, result)
        return result

    def _collect(self, good: pd.DataFrame, result: ChunkResult) -> None:
        """Turn clean rows into records, dropping exact repeats and flagging conflicts."""
        for row in good.itertuples(index=False):
            record = self._record(row._asdict())
            identity = digest(*record.values())
            # Stock is one figure per product and day: two different figures cannot both be right
            key = digest(record["as_of"], record["sku"]) if self.kind == "inventory" else None
            if identity in self.seen_rows and not (self.kind == "sales" and self.keep_repeats):
                result.duplicates += 1
            elif key is not None and key in self.seen_keys:
                result.problems.append(RowProblem(row.row_number, "sku", CONFLICT))
            else:
                self.seen_rows.add(identity)
                if key is not None:
                    self.seen_keys.add(key)
                result.records.append(record)

    def _record(self, row: dict) -> dict:
        record: dict = {
            "sku": row["sku"],
            "product_name": row["product_name"] or row["sku"],
            "category": row["category"] or DEFAULT_CATEGORY,
        }
        if self.kind == "sales":
            quantity, price = Decimal(row["quantity"]), Decimal(row["unit_price"])
            total = row["total_amount"]
            record |= {
                "sold_on": row["sold_on"],
                "quantity": quantity,
                "unit_price": price,
                "total_amount": (
                    Decimal(total) if total else (quantity * price).quantize(CENT, ROUND_HALF_UP)
                ),
                "order_ref": row["order_ref"] or None,
            }
        else:
            record |= {
                "as_of": row["as_of"],
                "quantity_on_hand": Decimal(row["quantity_on_hand"]),
                "unit_cost": Decimal(row["unit_cost"]) if row["unit_cost"] else None,
                "reorder_level": Decimal(row["reorder_level"]) if row["reorder_level"] else None,
            }
        # The order of keys is part of the identity above, so keep it stable
        return {key: record[key] for key in sorted(record)}


class _Checks:
    """Column checks on one DataFrame. Each marks bad rows and records why."""

    def __init__(self, frame: pd.DataFrame, problems: list[RowProblem], today: date) -> None:
        self.frame = frame
        self.problems = problems
        self.today = today
        self.bad = pd.Series(False, index=frame.index)

    def flag(self, mask: pd.Series, column: str, message: str) -> None:
        mask = mask & ~self.bad  # one problem per row and column is enough
        for number in self.frame.loc[mask, "row_number"]:
            self.problems.append(RowProblem(int(number), column, f"'{column}' {message}"))
        self.bad |= mask

    def text(self, name: str, required: set[str], max_length: int | None) -> None:
        column = self.frame[name] = (
            self.frame[name].str.replace(r"\s+", " ", regex=True).str.strip()
        )
        if name == "sku":
            column = self.frame[name] = column.str.upper()
        if name in required:
            self.flag(column == "", name, REQUIRED)
        self.flag(column.str.contains(CONTROL, regex=True), name, CONTROL_CHARS)
        limit = max_length or {"category": 100, "order_ref": 64}[name]
        self.flag(column.str.len() > limit, name, f"{TOO_LONG} (at most {limit} characters)")

    def date(self, name: str) -> None:
        raw = self.frame[name]
        iso_ok = raw.str.fullmatch(ISO_DATE)
        day_first_ok = raw.str.fullmatch(DAY_FIRST_DATE)
        iso = pd.to_datetime(raw.str[:10].where(iso_ok), format="%Y-%m-%d", errors="coerce")
        day_first = pd.to_datetime(raw.where(day_first_ok), format="%d/%m/%Y", errors="coerce")
        parsed = iso.fillna(day_first)

        self.flag(raw == "", name, REQUIRED)
        self.flag((raw != "") & parsed.isna(), name, NOT_DATE)
        self.flag(parsed > pd.Timestamp(self.today), name, FUTURE)
        self.flag(parsed < pd.Timestamp(EARLIEST), name, TOO_OLD)
        self.frame[name] = parsed.dt.date.astype(object).where(parsed.notna(), None)

    def totals(self, maximum: int) -> None:
        """A missing total is quantity x price. A given one must agree on sale or return."""
        quantity = pd.to_numeric(self.frame["quantity"], errors="coerce")
        price = pd.to_numeric(self.frame["unit_price"], errors="coerce")
        total = pd.to_numeric(self.frame["total_amount"], errors="coerce")
        missing = self.frame["total_amount"] == ""
        self.flag(missing & ((quantity * price).abs() > maximum), "total_amount", TOO_BIG)
        self.flag(total * quantity < 0, "total_amount", SIGN)

    def number(
        self,
        name: str,
        maximum: int,
        decimals: int,
        *,
        required: bool,
        zero: bool = True,
        signed: bool = False,
    ) -> None:
        raw = self.frame[name]
        # "-₹100" and "₹-100" are both minus one hundred
        cleaned = raw.str.replace(r"^(-?)\s*(?:₹|rs\.?|inr)\s*", r"\1", case=False, regex=True)
        present = cleaned != ""
        if required:
            self.flag(~present, name, REQUIRED)
        negative = cleaned.str.match(r"-\s*[0-9]")
        if not signed:
            self.flag(negative, name, NEGATIVE)
        unsigned = cleaned.str.replace(r"^-\s*", "", regex=True)
        well_formed = unsigned.str.fullmatch(NUMBER)
        self.flag(present & ~well_formed, name, NOT_NUMBER)

        digits = unsigned.str.replace(",", "", regex=False).where(well_formed, "")
        value = pd.to_numeric(digits, errors="coerce")
        self.flag(digits.str.contains(rf"\.[0-9]{{{decimals + 1},}}$", regex=True), name, DECIMALS)
        self.flag(value > maximum, name, TOO_BIG)
        if not zero:
            self.flag(well_formed & (value == 0), name, ZERO)
        # Exact text for Decimal later: no float rounding anywhere near money
        self.frame[name] = digits.mask(negative & well_formed, "-" + digits)
