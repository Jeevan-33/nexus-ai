"""Synthetic but realistic retail data, for tests and demos. No real business is described.

A small Indian grocery and household shop: prices in rupees, busier weekends, a festival
bump, slow growth, a few products that sell badly. The same seed always gives the same data,
so a test can calculate the expected totals independently.
"""

import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

# sku, name, category, price in rupees, how many are usually sold on a normal day
PRODUCTS = [
    ("GRO-001", "Basmati Rice 5kg", "Staples", "489.00", 4),
    ("GRO-002", "Toor Dal 1kg", "Staples", "164.00", 6),
    ("GRO-003", "Atta 10kg", "Staples", "412.00", 5),
    ("GRO-004", "Sunflower Oil 1L", "Staples", "139.00", 8),
    ("GRO-005", "Sugar 1kg", "Staples", "47.00", 14),
    ("GRO-006", "Iodised Salt 1kg", "Staples", "25.00", 12),
    ("DAI-001", "Full Cream Milk 1L", "Dairy", "68.00", 30),
    ("DAI-002", "Curd 400g", "Dairy", "42.00", 16),
    ("DAI-003", "Paneer 200g", "Dairy", "95.00", 7),
    ("DAI-004", "Butter 100g", "Dairy", "58.00", 6),
    ("SNK-001", "Masala Chips 52g", "Snacks", "20.00", 22),
    ("SNK-002", "Salted Peanuts 200g", "Snacks", "55.00", 7),
    ("SNK-003", "Glucose Biscuits 250g", "Snacks", "30.00", 18),
    ("SNK-004", "Instant Noodles 70g", "Snacks", "14.00", 25),
    ("BEV-001", "Tea Powder 500g", "Beverages", "245.00", 5),
    ("BEV-002", "Instant Coffee 100g", "Beverages", "310.00", 3),
    ("BEV-003", "Cola 2L", "Beverages", "95.00", 9),
    ("BEV-004", "Mango Juice 1L", "Beverages", "110.00", 6),
    ("PER-001", "Bathing Soap 100g", "Personal Care", "38.00", 15),
    ("PER-002", "Shampoo 340ml", "Personal Care", "225.00", 4),
    ("PER-003", "Toothpaste 150g", "Personal Care", "92.00", 8),
    ("HOU-001", "Dishwash Liquid 500ml", "Household", "115.00", 5),
    ("HOU-002", "Detergent Powder 1kg", "Household", "128.00", 6),
    ("HOU-003", "Floor Cleaner 1L", "Household", "175.00", 3),
    ("HOU-004", "Incense Sticks", "Household", "40.00", 1),
]
NOT_RESTOCKED = ("SNK-004", "BEV-002")  # these two are left to run low or out
FESTIVAL = (date(2026, 4, 10), date(2026, 4, 14))  # a week of heavier shopping
SALES_COLUMNS = ["date", "order_id", "sku", "product_name", "category", "qty", "price", "amount"]
INVENTORY_COLUMNS = [
    "snapshot_date", "sku", "product_name", "category", "stock", "cost_price", "reorder_level",
]  # fmt: skip


@dataclass
class Synthetic:
    sales: list[dict]
    inventory: list[dict]


def generate(seed: int = 7, start: date = date(2026, 1, 1), days: int = 120) -> Synthetic:
    rng = random.Random(seed)  # noqa: S311 - fake data only, not a security use
    sales: list[dict] = []
    order_number = 0
    stock = {sku: usual * rng.randint(18, 30) for sku, _n, _c, _p, usual in PRODUCTS}

    for offset in range(days):
        day = start + timedelta(days=offset)
        weekend = 1.25 if day.weekday() >= 5 else 1.0
        festival = 1.5 if FESTIVAL[0] <= day <= FESTIVAL[1] else 1.0
        growth = 1 + offset / (days * 8)
        # Lines are grouped into orders of one to four items
        todays = []
        for sku, name, category, price, usual in PRODUCTS:
            if rng.random() < 0.15:
                continue  # not every product sells every day
            quantity = max(1, round(usual * weekend * festival * growth * rng.uniform(0.6, 1.4)))
            todays.append((sku, name, category, price, quantity))
        rng.shuffle(todays)
        while todays:
            order_number += 1
            size = rng.randint(1, 4)
            for sku, name, category, price, quantity in todays[:size]:
                total = (Decimal(price) * quantity).quantize(Decimal("0.01"))
                sales.append(
                    {
                        "date": day.isoformat(),
                        "order_id": f"ORD-{order_number:06d}",
                        "sku": sku,
                        "product_name": name,
                        "category": category,
                        "qty": quantity,
                        "price": price,
                        "amount": f"{total:.2f}",
                    }
                )
                stock[sku] -= quantity
            todays = todays[size:]
        # A weekly delivery tops stock up, except for the products named above
        if day.weekday() == 0:
            for sku, _n, _c, _p, usual in PRODUCTS:
                if sku not in NOT_RESTOCKED:
                    stock[sku] = max(stock[sku], 0) + usual * rng.randint(6, 9)

    last = start + timedelta(days=days - 1)
    inventory = [
        {
            "snapshot_date": last.isoformat(),
            "sku": sku,
            "product_name": name,
            "category": category,
            "stock": max(stock[sku], 0),
            "cost_price": f"{Decimal(price) * Decimal('0.78'):.2f}",
            "reorder_level": usual * 5,
        }
        for sku, name, category, price, usual in PRODUCTS
    ]
    return Synthetic(sales, inventory)


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path: Path, rows: list[dict], columns: list[str]) -> None:
    from openpyxl import Workbook

    book = Workbook(write_only=True)
    sheet = book.create_sheet("Data")
    sheet.append(columns)
    for row in rows:
        sheet.append([row[column] for column in columns])
    book.save(path)
