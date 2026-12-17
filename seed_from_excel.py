from __future__ import annotations

import sys
from pathlib import Path

from app.db import _now_iso, get_conn, init_db
from app.excel_io import parse_profit_sheet_xlsx


def seed(profit_sheet_path: Path, force: bool = False) -> None:
    init_db()
    with get_conn() as conn:
        sale_count = conn.fetchone("SELECT COUNT(*) AS cnt FROM harvest_sales")["cnt"]
        he_count = conn.fetchone("SELECT COUNT(*) AS cnt FROM harvest_expenses")["cnt"]

        if (sale_count > 0 or he_count > 0) and not force:
            print(
                f"Database already has {sale_count} harvest sales and {he_count} harvest expenses. Pass --force to replace."
            )
            return

        if force:
            conn.execute("DELETE FROM harvest_sales")
            conn.execute("DELETE FROM harvest_expenses")

        parsed_profit = parse_profit_sheet_xlsx(profit_sheet_path.read_bytes())
        sales = parsed_profit["sales"]
        harvest_expenses = parsed_profit["harvest_expenses"]

        for row in sales:
            conn.insert(
                """
                INSERT INTO harvest_sales (
                    sale_date, crop_name, unit, quantity_sold, price_per_unit,
                    total_sales, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["sale_date"],
                    row["crop_name"],
                    row["unit"],
                    row["quantity_sold"],
                    row["price_per_unit"],
                    row["total_sales"],
                    row["notes"],
                    _now_iso(),
                ),
            )

        for row in harvest_expenses:
            conn.insert(
                """
                INSERT INTO harvest_expenses (
                    expense_date, expense_type, description, amount, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    row["expense_date"],
                    row["expense_type"],
                    row["description"],
                    row["amount"],
                    row["notes"],
                    _now_iso(),
                ),
            )

        print(
            f"Seeded {len(sales)} harvest sales and {len(harvest_expenses)} overall harvest expenses."
        )


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--force"]
    profit_path = Path(args[0]) if len(args) > 0 else Path(r"C:\Users\Hp\Downloads\Profit Sheet.xlsx")
    seed(profit_path, force=force_flag)
