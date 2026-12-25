"""Small datasets whose totals were calculated by hand, independently of the application.

SALES, in rupees:
  revenue 1197.75 = 200 + 91.50 + 100 + 400 + 305 + 101.25 (the last total is computed: 5 x 20.25)
  units 25, lines 6, orders 5, products 3
  A1 Rice 700.00 (7 units), B1 Soap 396.50 (13), C1 Tea 101.25 (5)
  Staples (A1 + C1) 801.25, Care (B1) 396.50
  March 1096.50 (20 units, 5 lines), April 101.25 (5 units, 1 line)
  1 March 2026 is a Sunday, so weeks (Monday first) start 23 Feb, 2 Mar, 9 Mar ...
"""

import io

from openpyxl import Workbook

# Messy but legitimate headers, as real shop exports have them
SALES_CSV = (
    b"Date,Order ID,SKU,Product Name,Category,Qty,Price,Amount\n"
    b"2026-03-01,O1,A1,Rice,Staples,2,100.00,200.00\n"
    b"2026-03-01,O1,B1,Soap,Care,3,30.50,91.50\n"
    b"2026-03-02,O2,A1,Rice,Staples,1,100.00,100.00\n"
    b"2026-03-08,O3,A1,Rice,Staples,4,100.00,400.00\n"
    b"2026-03-09,O4,B1,Soap,Care,10,30.50,305.00\n"
    b"2026-04-01,O5,C1,Tea,Staples,5,20.25,\n"
)

# As of 10 March: A1 14 in stock (sold 7 in the 30 days), B1 none, C1 below its reorder level,
# D1 never sold. C1 has no cost.
INVENTORY_CSV = (
    b"snapshot_date,sku,name,category,stock,cost_price,reorder_level\n"
    b"2026-03-10,A1,Rice,Staples,14,70.00,5\n"
    b"2026-03-10,B1,Soap,Care,0,20.00,10\n"
    b"2026-03-10,C1,Tea,Staples,8,,10\n"
    b"2026-03-10,D1,Salt,Staples,50,5.00,\n"
)

# A later count of one product
INVENTORY_LATER_CSV = b"snapshot_date,sku,stock,cost_price,reorder_level\n2026-03-20,A1,3,70.00,5\n"


def header_and_rows(*rows: str) -> bytes:
    return ("Date,SKU,Qty,Price\n" + "".join(f"{row}\n" for row in rows)).encode()


def workbook(rows: list[list], sheet_title: str = "Sheet1") -> bytes:
    """A real .xlsx file in memory, holding real numbers and dates, not text."""
    book = Workbook()
    sheet = book.active
    sheet.title = sheet_title
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
