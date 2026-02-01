from datetime import date
from unittest.mock import MagicMock, call

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from src.models import Order
from src.services.amazon import AmazonService


@pytest.fixture
def service():
    return AmazonService()


@pytest.fixture
def mock_page():
    return MagicMock()


@pytest.fixture
def mock_context(mock_page):
    context = MagicMock()
    context.new_page.return_value = mock_page
    return context


def test_properties(service):
    assert service.name == "amazon"
    assert service.login_url == AmazonService.AMAZON_HOME_URL


class TestCheckSession:
    def test_valid_session(self, service, mock_context, mock_page):
        # Setup
        mock_page.url = "https://www.amazon.co.jp/your-orders/orders?startIndex=0"
        
        # Execute
        result = service.check_session(mock_context)
        
        # Verify
        assert result is True
        mock_page.goto.assert_called_with(f"{AmazonService.AMAZON_ORDERS_URL}?startIndex=0")
        mock_page.close.assert_called_once()

    def test_invalid_session_redirect(self, service, mock_context, mock_page):
        # Setup
        mock_page.url = "https://www.amazon.co.jp/ap/signin?..."
        
        # Execute
        result = service.check_session(mock_context)
        
        # Verify
        assert result is False
        mock_page.close.assert_called_once()

    def test_navigation_error(self, service, mock_context, mock_page):
        # Setup
        mock_page.goto.side_effect = Exception("Network error")
        
        # Execute
        result = service.check_session(mock_context)
        
        # Verify
        assert result is False
        mock_page.close.assert_called_once()


class TestScrapeOrders:
    def test_scrape_single_page(self, service, mock_page):
        # Setup
        start_date = date(2026, 1, 1)
        end_date = date(2026, 1, 31)
        
        # Mock order card extraction
        mock_card = MagicMock()
        mock_page.query_selector_all.side_effect = [[mock_card], []]  # 1st page has 1 card, 2nd page empty
        
        # Mock extract_order_data return value
        service._extract_order_data = MagicMock(return_value={
            "dateText": "2026年1月15日",
            "orderId": "123-456",
            "amountText": "￥1,000"
        })
        
        # Execute
        orders = service.scrape_orders(mock_page, start_date, end_date)
        
        # Verify
        assert len(orders) == 1
        assert orders[0].date == date(2026, 1, 15)
        assert orders[0].order_id == "123-456"
        assert orders[0].amount == 1000
        
        # Check pagination
        assert mock_page.goto.call_count == 2
        mock_page.goto.assert_has_calls([
            call(f"{AmazonService.AMAZON_ORDERS_URL}?startIndex=0"),
            call(f"{AmazonService.AMAZON_ORDERS_URL}?startIndex=10")
        ])

    def test_stop_when_older_date_found(self, service, mock_page):
        # Setup
        start_date = date(2026, 1, 10)
        end_date = date(2026, 1, 20)
        
        # Card 1: New (in range)
        # Card 2: Old (out of range, should stop)
        mock_card1 = MagicMock()
        mock_card2 = MagicMock()
        mock_page.query_selector_all.return_value = [mock_card1, mock_card2]
        
        service._extract_order_data = MagicMock(side_effect=[
            {"dateText": "2026年1月15日", "orderId": "1", "amountText": "100"},
            {"dateText": "2026年1月5日", "orderId": "2", "amountText": "200"},
        ])
        
        # Execute
        orders = service.scrape_orders(mock_page, start_date, end_date)
        
        # Verify
        assert len(orders) == 1
        assert orders[0].order_id == "1"
        # Should not process next page
        assert mock_page.goto.call_count == 1

    def test_session_expired(self, service, mock_page):
        # Setup
        mock_page.url = AmazonService.AMAZON_SIGNIN_URL_PATTERN
        
        # Execute & Verify
        with pytest.raises(Exception, match="Session expired"):
            service.scrape_orders(mock_page, date.today(), date.today())


class TestSaveInvoices:
    def test_save_invoices_success(self, service, mock_context):
        # Setup
        output_dir = MagicMock()
        orders = [
            Order(date=date(2026, 1, 1), order_id="111", amount=100),
            Order(date=date(2026, 1, 2), order_id="222", amount=200),
        ]
        
        mock_page1 = MagicMock()
        mock_page2 = MagicMock()
        # Mocking minimal PARALLEL_PAGES behavior (assuming 2 pages created)
        mock_context.new_page.side_effect = [mock_page1, mock_page2]
        
        # Execute
        service.save_invoices(mock_context, orders, output_dir)
        
        # Verify
        assert mock_page1.goto.called
        assert mock_page2.goto.called
        assert mock_page1.pdf.called
        assert mock_page2.pdf.called
        assert mock_page1.close.called
        assert mock_page2.close.called
class TestUtils:
    """Tests for internal utility methods."""

    def test_parse_date_japanese_format(self, service):
        """Should parse Japanese date format."""
        assert service._parse_date("2026年1月21日") == date(2026, 1, 21)

    def test_parse_date_with_spaces(self, service):
        """Should handle dates with extra whitespace."""
        assert service._parse_date("  2025年12月5日  ") == date(2025, 12, 5)

    def test_parse_date_invalid_returns_none(self, service):
        """Should return None for invalid date format."""
        assert service._parse_date("invalid date") is None

    def test_parse_amount_with_yen_symbol(self, service):
        """Should parse amount with yen symbol."""
        assert service._parse_amount("¥2,980") == 2980

    def test_parse_amount_without_comma(self, service):
        """Should parse amount without comma."""
        assert service._parse_amount("¥379") == 379

    def test_parse_amount_fullwidth_yen_symbol(self, service):
        """Should parse amount with full-width yen symbol (￥)."""
        assert service._parse_amount("￥470") == 470

    def test_parse_amount_invalid_returns_zero(self, service):
        """Should return 0 for invalid amount."""
        assert service._parse_amount("invalid") == 0

    def test_invoice_url_generation(self, service):
        """Should build correct invoice URL."""
        order_id = "D01-9172057-8309835"
        url = service.AMAZON_INVOICE_URL_TEMPLATE.format(order_id=order_id)
        assert url == "https://www.amazon.co.jp/gp/css/summary/print.html?orderID=D01-9172057-8309835"
