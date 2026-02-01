from datetime import date
from unittest.mock import MagicMock

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from src.services.mobilesuica import MobilesuicaService


@pytest.fixture
def service():
    return MobilesuicaService()


@pytest.fixture
def mock_page():
    return MagicMock()


@pytest.fixture
def mock_context(mock_page):
    context = MagicMock()
    context.new_page.return_value = mock_page
    return context


def test_properties(service):
    assert service.name == "mobilesuica"
    assert service.login_url == MobilesuicaService.BASE_URL
    assert service.REFUND_HISTORY_URL == "https://www.mobilesuica.com/kh/ph/RefundHistory.aspx"


class TestCheckSession:
    def test_valid_session(self, service, mock_context, mock_page):
        mock_page.wait_for_selector.side_effect = None  # no raise
        result = service.check_session(mock_context)
        assert result is True
        mock_page.goto.assert_called_with(MobilesuicaService.REFUND_HISTORY_URL)
        mock_page.close.assert_called_once()

    def test_invalid_session_no_form(self, service, mock_context, mock_page):
        mock_page.wait_for_selector.side_effect = PlaywrightTimeout("timeout")
        result = service.check_session(mock_context)
        assert result is False
        mock_page.close.assert_called_once()

    def test_navigation_error(self, service, mock_context, mock_page):
        mock_page.goto.side_effect = Exception("Network error")
        result = service.check_session(mock_context)
        assert result is False
        mock_page.close.assert_called_once()


class TestParseAmount:
    def test_parse_charge_amount(self, service):
        assert service._parse_amount("入金（チャージ）額：10,000円") == 10000

    def test_parse_empty(self, service):
        assert service._parse_amount("") == 0
        assert service._parse_amount("no digits") == 0


class TestScrapeOrders:
    def test_scrape_empty_list(self, service, mock_page):
        mock_page.wait_for_selector.side_effect = None
        mock_page.query_selector_all.return_value = []
        mock_page.locator.return_value.filter.return_value.count.return_value = 1
        mock_page.locator.return_value.filter.return_value.first.element_handle.return_value = None
        orders = service.scrape_orders(
            mock_page, date(2026, 1, 1), date(2026, 1, 31)
        )
        assert orders == []

    def test_scrape_parsing_row(self, service, mock_page):
        mock_page.wait_for_selector.side_effect = None
        mock_page.wait_for_load_state.side_effect = None

        # One data row
        mock_font_sl = MagicMock()
        mock_font_sl.inner_text.return_value = "26/01/15"
        mock_date_td = MagicMock()
        mock_date_td.inner_text.return_value = "26/01/15"
        mock_date_tds = [mock_font_sl]

        mock_content_li = MagicMock()
        mock_content_li.inner_text.return_value = "入金（チャージ）額：10,000円"

        mock_btn = MagicMock()
        mock_btn.get_attribute.return_value = None  # no disableButton

        mock_tr = MagicMock()
        mock_tr.query_selector_all.side_effect = lambda sel: mock_date_tds if "font.sl" in sel else []
        mock_tr.query_selector.side_effect = lambda sel: (
            mock_content_li if sel == "td.type ul li.list_title" else (mock_btn if "button" in sel else None)
        )

        mock_page.query_selector_all.return_value = [mock_tr]
        mock_page.locator.return_value.filter.return_value.count.return_value = 1
        mock_page.locator.return_value.filter.return_value.first.element_handle.return_value = None

        orders = service.scrape_orders(
            mock_page, date(2026, 1, 1), date(2026, 1, 31)
        )

        assert len(orders) == 1
        assert orders[0].date == date(2026, 1, 15)
        assert orders[0].amount == 10000
        assert orders[0].order_id == "2026-01-15_0"
        assert orders[0].service == "mobilesuica"
        assert orders[0].receipt_url == "0"


class TestSaveInvoices:
    def test_save_invoices_skips_no_receipt_url(self, service, mock_context, mock_page, tmp_path):
        from src.models import Order
        orders = [
            Order(date(2026, 1, 15), "2026-01-15_0", 10000, "mobilesuica", None),
        ]
        service.save_invoices(mock_context, orders, tmp_path)
        mock_page.goto.assert_not_called()

    def test_save_invoices_opens_print_and_pdf(self, service, mock_context, mock_page, tmp_path):
        from src.models import Order
        orders = [
            Order(date(2026, 1, 15), "2026-01-15_0", 10000, "mobilesuica", "0"),
        ]
        mock_page.wait_for_selector.side_effect = None
        mock_page.wait_for_load_state.side_effect = None

        mock_btn = MagicMock()
        mock_btn.get_attribute.return_value = None
        mock_tr = MagicMock()
        mock_tr.query_selector.return_value = mock_btn
        mock_page.query_selector_all.return_value = [mock_tr]
        mock_page.locator.return_value.filter.return_value.count.return_value = 1
        mock_page.locator.return_value.filter.return_value.first.element_handle.return_value = None

        # 印刷ボタンクリックでPDFダウンロードが開始される
        mock_download = MagicMock()
        mock_download_info = MagicMock()
        mock_download_info.value = mock_download
        mock_page.expect_download.return_value.__enter__.return_value = mock_download_info
        mock_page.expect_download.return_value.__exit__.return_value = None

        service.save_invoices(mock_context, orders, tmp_path)

        mock_page.goto.assert_any_call(MobilesuicaService.REFUND_HISTORY_URL)
        mock_btn.click.assert_called_once()
        mock_download.save_as.assert_called_once()
