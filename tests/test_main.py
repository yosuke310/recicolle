from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from src.main import app, get_default_date_range, parse_date_arg


runner = CliRunner()


class TestParseDateArg:
    def test_parse_date_arg_valid(self):
        result = parse_date_arg("2026-01-01")
        assert result == date(2026, 1, 1)

    def test_parse_date_arg_none_returns_none(self):
        result = parse_date_arg(None)
        assert result is None

    def test_parse_date_arg_invalid_raises(self):
        with pytest.raises(ValueError):
            parse_date_arg("invalid-date")


class TestGetDefaultDateRange:
    def test_get_default_date_range_both_none(self):
        # Mock today to be stable
        today = date(2026, 2, 1)
        with patch("src.main.date") as mock_date:
            mock_date.today.return_value = today
            mock_date.side_effect = lambda *args, **kw: date(*args, **kw)
            
            start, end = get_default_date_range(None, None)
            assert end == today
            assert start == date(2026, 1, 2)  # 30 days ago

    def test_get_default_date_range_with_start(self):
        start_input = date(2026, 1, 1)
        today = date(2026, 2, 1)
        with patch("src.main.date") as mock_date:
            mock_date.today.return_value = today
            mock_date.side_effect = lambda *args, **kw: date(*args, **kw)

            start, end = get_default_date_range(start_input, None)
            assert start == start_input
            assert end == today

    def test_get_default_date_range_with_end(self):
        end_input = date(2026, 1, 31)
        
        start, end = get_default_date_range(None, end_input)
        assert end == end_input
        # start should be 30 days before end
        assert start == date(2026, 1, 1)

    def test_get_default_date_range_both_provided(self):
        start_input = date(2026, 1, 1)
        end_input = date(2026, 1, 31)
        
        start, end = get_default_date_range(start_input, end_input)
        assert start == start_input
        assert end == end_input


class TestCliHelp:
    def test_cli_help(self):
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "各サービスの注文履歴から請求書PDFとCSVを取得します" in result.stdout
