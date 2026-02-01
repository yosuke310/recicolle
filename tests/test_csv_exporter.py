"""Tests for CSV exporter module."""

from datetime import date
from pathlib import Path

import pytest

from src.csv_exporter import export_csv
from src.models import Order


class TestOrder:
    """Tests for Order dataclass."""

    def test_order_creation(self) -> None:
        """Order should store date, order_id, and amount."""
        order = Order(
            date=date(2026, 1, 21),
            order_id="D01-9172057-8309835",
            amount=379,
        )

        assert order.date == date(2026, 1, 21)
        assert order.order_id == "D01-9172057-8309835"
        assert order.amount == 379


class TestExportCsv:
    """Tests for export_csv function."""

    def test_export_csv_creates_file(self, tmp_path: Path) -> None:
        """export_csv should create a CSV file at the specified path."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        assert output_path.exists()

    def test_export_csv_header(self, tmp_path: Path) -> None:
        """CSV should have correct header row."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert lines[0] == "日付,支払先・内容,経費科目,金額"

    def test_export_csv_data_row(self, tmp_path: Path) -> None:
        """CSV should have correct data rows with slash date format."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert lines[1] == "2026/01/21,新聞図書費,新聞図書費,379"

    def test_export_csv_multiple_orders(self, tmp_path: Path) -> None:
        """CSV should handle multiple orders."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
            Order(date=date(2026, 1, 21), order_id="D01-002", amount=400),
            Order(date=date(2026, 1, 19), order_id="D01-003", amount=1280),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert len(lines) == 4  # header + 3 data rows
        assert lines[1] == "2026/01/21,新聞図書費,新聞図書費,379"
        assert lines[2] == "2026/01/21,新聞図書費,新聞図書費,400"
        assert lines[3] == "2026/01/19,新聞図書費,新聞図書費,1280"

    def test_export_csv_excludes_zero_amount(self, tmp_path: Path) -> None:
        """CSV should exclude orders with amount = 0."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
            Order(date=date(2026, 1, 21), order_id="D01-002", amount=0),
            Order(date=date(2026, 1, 19), order_id="D01-003", amount=400),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert len(lines) == 3  # header + 2 data rows (excluding zero amount)
        assert lines[1] == "2026/01/21,新聞図書費,新聞図書費,379"
        assert lines[2] == "2026/01/19,新聞図書費,新聞図書費,400"

    def test_export_csv_excludes_negative_amount(self, tmp_path: Path) -> None:
        """CSV should exclude orders with negative amount."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
            Order(date=date(2026, 1, 21), order_id="D01-002", amount=-100),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert len(lines) == 2  # header + 1 data row
        assert lines[1] == "2026/01/21,新聞図書費,新聞図書費,379"

    def test_export_csv_empty_orders(self, tmp_path: Path) -> None:
        """CSV should handle empty order list (header only)."""
        orders: list[Order] = []
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert len(lines) == 1  # header only
        assert lines[0] == "日付,支払先・内容,経費科目,金額"

    def test_export_csv_utf8_bom(self, tmp_path: Path) -> None:
        """CSV should be encoded with UTF-8 BOM for Excel compatibility."""
        orders = [
            Order(date=date(2026, 1, 21), order_id="D01-001", amount=379),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        raw_bytes = output_path.read_bytes()
        assert raw_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM

    def test_export_csv_mobilesuica_fixed_columns(self, tmp_path: Path) -> None:
        """CSV should use Suica(携帯決済) and 電車代 for mobilesuica orders."""
        orders = [
            Order(
                date=date(2026, 1, 15),
                order_id="2026-01-15_0",
                amount=10000,
                service="mobilesuica",
            ),
        ]
        output_path = tmp_path / "orders.csv"

        export_csv(orders, output_path)

        content = output_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")
        assert lines[1] == "2026/01/15,Suica(携帯決済),電車代,10000"
