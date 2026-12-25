# Data pipeline and upload guide

How a sales or stock file becomes a chart: **Extract → Transform → Validate → Load → Analyze**.

```mermaid
flowchart LR
    U["Browser: POST /api/v1/datasets"] --> G["Gate: sign-in, role, size, rate"]
    G --> E["Extract: detect type, stream rows"]
    E --> T["Transform: map headers, clean text"]
    T --> V["Validate: dates, numbers, duplicates"]
    V --> L["Load: one transaction, tenant scoped"]
    L --> A["Analyze: SQL aggregates"]
    A --> C["Charts and exports"]
```

## The stages

| Stage | What happens | Code |
|---|---|---|
| Gate | Analyst or admin only. 10 MB, 30 uploads an hour per organization, 2 imports at once. The file goes to a private temporary file, is hashed, and is deleted when the request ends | `services/datasets.py` |
| Extract | The type comes from the bytes, not the name. CSV (UTF-8; comma, semicolon or tab) or `.xlsx` (first sheet, no macros, zip bombs and memory traps refused, formulas never run). Rows are streamed | `ingestion/extract.py` |
| Transform | Headers are matched to a fixed list; unknown columns are dropped. Text is trimmed, SKUs upper-cased | `ingestion/columns.py`, `ingestion/validate.py` |
| Validate | pandas checks 10,000 rows at a time. Any bad row rejects the whole file; errors name the row and column, never the value | `ingestion/validate.py` |
| Load | Products, then rows, in one transaction. The organization comes from the signed-in user, enforced by Row-Level Security and composite foreign keys | `ingestion/load.py` |
| Analyze | PostgreSQL sums exact `NUMERIC` values. The API returns decimal strings | `services/analytics.py` |

## Columns

Header case and spacing do not matter, and a note in brackets such as `(INR)` is ignored.

### Sales

| Column | Required | Accepted headers |
|---|---|---|
| Date | yes | sold_on, date, order_date, sale_date, sales_date, invoice_date, transaction_date |
| Product code | yes | sku, product_code, item_code, product_id, item_sku, code |
| Quantity | yes | quantity, qty, units, units_sold, quantity_sold |
| Unit price | yes | unit_price, price, selling_price, rate, price_per_unit |
| Line total | | total_amount, total, amount, revenue, line_total, sales_amount |
| Product name | | product_name, name, product, item, item_name, description |
| Category | | category, product_category, department |
| Order reference | | order_ref, order_id, order_no, order_number, invoice_no, bill_no |

### Inventory

| Column | Required | Accepted headers |
|---|---|---|
| Count date | yes | as_of, date, snapshot_date, stock_date, as_of_date |
| Product code | yes | sku, product_code, item_code, product_id, item_sku, code |
| Stock on hand | yes | quantity_on_hand, stock, qty_on_hand, on_hand, closing_stock, stock_quantity, quantity |
| Unit cost | | unit_cost, cost, cost_price, cost_per_unit |
| Reorder level | | reorder_level, reorder_point, min_stock, minimum_stock |
| Name, category | | as for sales |

## Rules worth knowing

- **Dates:** `YYYY-MM-DD` or `DD/MM/YYYY` (day first). From 2000 up to today in India.
- **Numbers:** `125000`, `1,25,000` or `125,000`, with or without `₹`, `Rs` or `INR`. A negative quantity is a return. Prices are never negative, and a given total must have the same sign as the quantity.
- **Missing values:** a missing required value rejects the file. A missing total is quantity × price, a missing name is the SKU, a missing category is `Uncategorized`. A missing cost stays empty and is left out of stock value.
- **Repeated rows:** identical rows within one file are imported once and counted as duplicates. If they are separate real sales, tick "keep repeated rows".
- **Repeated files:** the same bytes are refused. A different sales file covering the same dates is imported with a warning, and may double count: replace or delete the older upload.
- **Stock:** the newest count per product is used. For two files on one day, the later upload wins.

## Returns

Revenue and units are net of returns. The summary also reports `returned_value` and `units_returned`. A return does not count as an order.

## Deleting and replacing

Analysts and admins, after entering their password again. Wrong guesses are rate limited and both actions are audited.

- **Delete:** removes the upload, its rows, and products nothing else refers to.
- **Replace:** removes the old upload and imports the new file in one transaction. If the new file is rejected, the old data stays. Sales replace sales, stock replaces stock.

## Excel limits

Apart from the sheets, a workbook may hold at most 10 MB once unpacked. A single row may hold at most 50,000 XML elements or 1 MB of text. Larger files should be saved as CSV.

## Worked example

`sample-data/synthetic/demo-sales.csv`:

```
Date,Order ID,SKU,Product Name,Category,Qty,Price (INR),Amount
02/03/2026,INV-1,ric-5,Basmati Rice 5kg,Staples,2,489,978
02/03/2026,INV-1,MLK-1,Milk 1L,Dairy,6,68,408
04/03/2026,INV-2,RIC-5,Basmati Rice 5kg,Staples,1,489,
10/03/2026,INV-3,TEA-5,Tea 500g,Beverages,4,₹245,980
10/03/2026,INV-3,TEA-5,Tea 500g,Beverages,4,245.00,980
12/03/2026,INV-4,MLK-1,Milk 1L,Dairy,10,68,680
18/03/2026,INV-5,RIC-5,Basmati Rice 5kg,Staples,3,489,"1,467"
```

1. **Extract:** plain UTF-8 text, so CSV. Seven data rows.
2. **Transform:** `Price (INR)` becomes `unit_price`; `ric-5` becomes `RIC-5`; `₹245` becomes `245`.
3. **Validate:** all dates and numbers pass. Rows 5 and 6 are the same sale, so one is skipped. The empty total becomes 1 × 489.
4. **Load:** 3 products and 6 sales rows. Reply: `rows_total 7, rows_imported 6, rows_duplicate 1`.
5. **Analyze:** `GET /api/v1/analytics/revenue-trend?interval=week`

| Week starting | Calculation | Revenue |
|---|---|---|
| 2 March | 978 + 408 + 489 | 1875.00 |
| 9 March | 980 + 680 | 1660.00 |
| 16 March | 1467 | 1467.00 |
| **Total** | | **5002.00** |

6. **Chart:** the Analytics page draws those three points as bars.

`demo-bad.csv` holds 31 February and a quantity of -2. It is rejected with both rows listed and nothing is saved. `demo-stock.csv` adds stock: rice is low, milk is out, stock value is ₹9,120.

## Endpoints

| Endpoint | Who |
|---|---|
| `POST /datasets` (`keep_repeats`, `replaces` + `password`) | Analyst, admin |
| `DELETE /datasets/{id}` (`password`) | Analyst, admin |
| `GET /datasets`, `/datasets/{id}`, `/datasets/{id}/errors` | Any member |
| `GET /analytics/summary`, `/revenue-trend`, `/top-products`, `/revenue-by-category` (`from`, `to`) | Any member |
| `GET /analytics/inventory/summary`, `/inventory/items` (`as_of`) | Any member |
| `GET /reports/export` (`report`, `format`, `from`, `to`) | Analyst, admin |

## Not built

- MFA, so deletion is confirmed by password only.
- Choosing columns by hand when headers are not recognised.
- Retention command and deletion ledger.
- Linking a return to the sale it reverses.
