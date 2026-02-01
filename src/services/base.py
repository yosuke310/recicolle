from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path

from playwright.sync_api import Page, BrowserContext

from src.models import Order


class ServiceBase(ABC):
    """Abstract base class for services."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Service identifier (e.g., "amazon", "note")."""

    @property
    @abstractmethod
    def login_url(self) -> str:
        """Login page URL."""

    @property
    def post_login_url(self) -> str | None:
        """Optional URL to open after login (e.g. member menu top) before saving session. Default None."""
        return None

    @abstractmethod
    def check_session(self, context: BrowserContext) -> bool:
        """Check if the session is valid.

        Run in headless mode. Access a page that requires login
        and check if redirected to the login page.

        Returns:
            True if session is valid, False otherwise.
        """

    @abstractmethod
    def scrape_orders(
        self, page: Page, start_date: date, end_date: date
    ) -> list[Order]:
        """Scrape order history.

        Returns:
            List of orders within the specified date range.
        """

    @abstractmethod
    def save_invoices(
        self,
        context: BrowserContext,
        orders: list[Order],
        output_dir: Path,
        **kwargs: object,
    ) -> None:
        """Save invoice PDFs.

        Filename format: {service}_{date}_{order_id}.pdf
        Implementations may accept optional page= for reusing the scrape page (e.g. mobilesuica).
        """
