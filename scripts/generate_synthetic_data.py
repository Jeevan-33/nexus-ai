"""Write synthetic sales and inventory files for trying the upload.

Run: python scripts/generate_synthetic_data.py [folder]   (default: sample-data/synthetic)
Uses the backend's Python environment, because it needs openpyxl.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.synthetic import (  # noqa: E402
    INVENTORY_COLUMNS,
    SALES_COLUMNS,
    generate,
    write_csv,
    write_xlsx,
)


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sample-data" / "synthetic"
    folder.mkdir(parents=True, exist_ok=True)
    data = generate()
    write_csv(folder / "sales.csv", data.sales, SALES_COLUMNS)
    write_xlsx(folder / "sales.xlsx", data.sales, SALES_COLUMNS)
    write_csv(folder / "inventory.csv", data.inventory, INVENTORY_COLUMNS)
    write_xlsx(folder / "inventory.xlsx", data.inventory, INVENTORY_COLUMNS)
    print(f"{len(data.sales)} sales lines and {len(data.inventory)} stock rows written to {folder}")


if __name__ == "__main__":
    main()
