from datetime import date
from unittest.mock import MagicMock

import pytest

from src.services.note import NoteService


@pytest.fixture
def service():
    return NoteService()


@pytest.fixture
def mock_page():
    return MagicMock()


@pytest.fixture
def mock_context(mock_page):
    context = MagicMock()
    context.new_page.return_value = mock_page
    return context


def test_properties(service):
    assert service.name == "note"
    assert service.login_url == NoteService.NOTE_HOME_URL


class TestCheckSession:
    def test_valid_session(self, service, mock_context, mock_page):
        # Setup
        mock_page.url = NoteService.NOTE_PURCHASES_URL
        
        # Execute
        result = service.check_session(mock_context)
        
        # Verify
        assert result is True
        mock_page.goto.assert_called_with(NoteService.NOTE_PURCHASES_URL)
        mock_page.close.assert_called_once()

    def test_invalid_session_redirect(self, service, mock_context, mock_page):
        # Setup
        mock_page.url = "https://note.com/login?..."
        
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
    def test_scrape_empty_page(self, service, mock_page):
        # Setup
        mock_page.url = NoteService.NOTE_PURCHASES_URL
        mock_page.query_selector_all.return_value = []
        
        # Execute
        orders = service.scrape_orders(mock_page, date(2026, 1, 1), date(2026, 1, 31))
        
        # Verify
        assert orders == []

    def test_scrape_parsing_logic(self, service, mock_page):
        # Setup
        mock_page.url = NoteService.NOTE_PURCHASES_URL
        start_date = date(2026, 1, 1)
        end_date = date(2026, 1, 31)

        # Mock an item
        mock_item = MagicMock()
        mock_title = MagicMock()
        mock_title.inner_text.return_value = " 週刊均衡 "
        mock_time = MagicMock()
        mock_time.get_attribute.return_value = "2026-01-28 17:54:05"
        mock_amount = MagicMock()
        mock_amount.inner_text.return_value = "500円"
        mock_link = MagicMock()
        mock_link.get_attribute.return_value = "https://note.com/user/n/ne3af9fbd5fee"
        mock_menu_btn = MagicMock()

        # query_selector behavior for mock_item
        def mock_query_selector(selector):
            if selector == "h3 span": return mock_title
            if selector == "time": return mock_time
            if selector == ".text-text-success": return mock_amount
            if selector == "a": return mock_link
            if selector == "button:has(svg[aria-label='その他'])": return mock_menu_btn
            return None
        
        mock_item.query_selector.side_effect = mock_query_selector
        mock_page.query_selector_all.return_value = [mock_item]

        # Execute
        orders = service.scrape_orders(mock_page, start_date, end_date)

        # Verify
        assert len(orders) == 1
        assert orders[0].date == date(2026, 1, 28)
        assert orders[0].amount == 500
        assert orders[0].order_id == "ne3af9fbd5fee"
        assert orders[0].service == "note"
        assert orders[0].receipt_url == "pending"
        
    def test_scrape_multiple_months(self, service, mock_page):
        # Setup
        mock_page.url = NoteService.NOTE_PURCHASES_URL
        start_date = date(2025, 12, 1)
        end_date = date(2026, 1, 1)
        mock_page.query_selector_all.return_value = []
        
        # Execute
        service.scrape_orders(mock_page, start_date, end_date)
        
        # Verify
        mock_page.goto.assert_any_call(f"{NoteService.NOTE_PURCHASES_URL}?date=202512")
        mock_page.goto.assert_any_call(f"{NoteService.NOTE_PURCHASES_URL}?date=202601")


class TestSaveInvoices:
    def test_save_invoices_clicking_flow(self, service, mock_context, mock_page, tmp_path):
        # Setup
        from src.models import Order
        orders = [
            Order(date(2026, 1, 1), "membership", 500, "note", "pending"),
            Order(date(2026, 1, 1), "membership", 500, "note", "pending"), # Duplicate
            Order(date(2026, 1, 2), "id2", 1000, "note", None) # No receipt
        ]
        
        # Mock locator behavior
        mock_row = MagicMock()
        mock_menu_btn = MagicMock()
        mock_receipt_btn = MagicMock()
        
        # row = page.locator(...).first
        mock_page.locator.return_value.first = mock_row
        # menu_btn = row.locator(...)
        mock_row.locator.return_value = mock_menu_btn
        
        # page.locator("text=領収書").last
        def page_locator_side_effect(selector):
            if "text=領収書" in selector:
                mock_l = MagicMock()
                mock_l.last = mock_receipt_btn
                return mock_l
            return mock_page.locator.return_value
            
        mock_page.locator.side_effect = page_locator_side_effect
        
        mock_receipt_page = MagicMock()
        mock_context.expect_page.return_value.__enter__.return_value = mock_receipt_page
        
        # Execute
        service.save_invoices(mock_context, orders, tmp_path)
        
        # Verify
        mock_page.goto.assert_any_call(f"{NoteService.NOTE_PURCHASES_URL}?date=202601")
        assert mock_receipt_page.value.pdf.call_count == 2
        
        # Check if versioned file was used (deterministic: first is no suffix, second is _2)
        paths = [call.kwargs["path"] for call in mock_receipt_page.value.pdf.call_args_list]
        assert any("note_2026-01-01_membership.pdf" in p for p in paths)
        assert any("note_2026-01-01_membership_2.pdf" in p for p in paths)
