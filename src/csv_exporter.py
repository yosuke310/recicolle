"""CSV exporter for order data."""

import csv
from pathlib import Path

from src.models import Order


def export_csv(orders: list[Order], output_path: Path | str) -> None:
    """Export orders to CSV file.

    Orders with amount <= 0 are excluded.

    Args:
        orders: List of orders to export.
        output_path: Path to the output CSV file.
    """
    path = Path(output_path)

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)

        writer.writerow(["日付", "支払先・内容", "経費科目", "金額"])

        for order in orders:
            if order.amount <= 0:
                continue

            if order.service == "mobilesuica":
                payment_desc = "Suica(携帯決済)"
                expense_category = "電車代"
            else:
                payment_desc = "新聞図書費"
                expense_category = "新聞図書費"

            writer.writerow([
                order.date.strftime("%Y/%m/%d"),
                payment_desc,
                expense_category,
                order.amount,
            ])
