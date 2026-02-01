from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from playwright.sync_api import BrowserContext, Page

from src.models import Order
from src.services import ServiceBase


def test_service_base_instantiation_fails():
    """ServiceBase should not be instantiable."""
    with pytest.raises(TypeError):
        ServiceBase()  # type: ignore


def test_concrete_service_implementation():
    """Concrete class implementing all abstract methods should be instantiable."""

    class TestService(ServiceBase):
        @property
        def name(self) -> str:
            return "test_service"

        @property
        def login_url(self) -> str:
            return "https://example.com/login"

        def check_session(self, context: BrowserContext) -> bool:
            return True

        def scrape_orders(
            self, page: Page, start_date: date, end_date: date
        ) -> list[Order]:
            return []

        def save_invoices(
            self, context: BrowserContext, orders: list[Order], output_dir: Path
        ) -> None:
            pass

    service = TestService()
    assert service.name == "test_service"
    assert service.login_url == "https://example.com/login"
    assert service.check_session(MagicMock()) is True
    assert service.scrape_orders(MagicMock(), date.today(), date.today()) == []
    service.save_invoices(MagicMock(), [], Path("."))


def test_missing_implementation_fails():
    """Concrete class missing abstract methods should fail to instantiate."""

    class IncompleteService(ServiceBase):  # type: ignore
        @property
        def name(self) -> str:
            return "incomplete"

    with pytest.raises(TypeError):
        IncompleteService()
