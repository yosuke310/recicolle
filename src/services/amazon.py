import re
from datetime import date, datetime
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, TimeoutError as PlaywrightTimeout

from src.models import Order
from src.services.base import ServiceBase


class AmazonService(ServiceBase):
    """Amazon service implementation."""

    # Constants
    AMAZON_HOME_URL = "https://www.amazon.co.jp/?language=ja_JP"
    AMAZON_ORDERS_URL = "https://www.amazon.co.jp/your-orders/orders"
    AMAZON_ORDERS_URL_PATTERN = "/your-orders/"
    AMAZON_SIGNIN_URL_PATTERN = "/ap/signin"
    AMAZON_INVOICE_URL_TEMPLATE = "https://www.amazon.co.jp/gp/css/summary/print.html?orderID={order_id}"

    LOGIN_TIMEOUT_MS = 300000
    ORDER_CARD_TIMEOUT_MS = 15000
    INVOICE_SELECTOR_TIMEOUT_MS = 5000
    ORDERS_PER_PAGE = 10
    
    PDF_MARGIN = {"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"}
    PARALLEL_PAGES = 2

    @property
    def name(self) -> str:
        return "amazon"

    @property
    def login_url(self) -> str:
        return self.AMAZON_HOME_URL

    def check_session(self, context: BrowserContext) -> bool:
        """Check if the session is valid.

        Returns:
            True if session is valid, False otherwise.
        """
        page = context.new_page()
        try:
            # Test if session is valid by navigating to orders
            page.goto(f"{self.AMAZON_ORDERS_URL}?startIndex=0")
            page.wait_for_load_state("domcontentloaded")

            if self.AMAZON_SIGNIN_URL_PATTERN in page.url:
                return False
            
            return True
        except Exception:
            return False
        finally:
            page.close()

    def scrape_orders(
        self, page: Page, start_date: date, end_date: date
    ) -> list[Order]:
        """Scrape orders from Amazon order history."""
        orders: list[Order] = []
        start_index = 0

        while True:
            url = f"{self.AMAZON_ORDERS_URL}?startIndex={start_index}"
            page.goto(url)
            page.wait_for_load_state("domcontentloaded")

            # Check if redirected to login page
            if self.AMAZON_SIGNIN_URL_PATTERN in page.url:
                # Caller should handle re-login if needed, but here we just stop or raise
                raise Exception("Session expired during scraping")

            # Wait for order cards with error handling
            try:
                page.wait_for_selector(".order-card", timeout=self.ORDER_CARD_TIMEOUT_MS)
            except PlaywrightTimeout:
                # No orders or timeout
                # Check if there are really no orders or just a timeout
                # If "0 orders" message exists, break. For now, assume timeout means end or error.
                # But scraping loop usually breaks when no cards found.
                pass

            order_cards = page.query_selector_all(".order-card")

            if not order_cards:
                break

            found_older = False
            for card in order_cards:
                data = self._extract_order_data(card)
                if not data:
                    continue

                order_date = self._parse_date(data["dateText"])
                if order_date is None:
                    continue

                if order_date < start_date:
                    found_older = True
                    break

                if not (start_date <= order_date <= end_date):
                    continue

                amount = self._parse_amount(data["amountText"])
                orders.append(Order(date=order_date, order_id=data["orderId"], amount=amount))

            if found_older:
                break

            start_index += self.ORDERS_PER_PAGE

        return orders

    def save_invoices(
        self,
        context: BrowserContext,
        orders: list[Order],
        output_dir: Path,
        **kwargs: object,
    ) -> None:
        """Save invoice PDFs for all orders using parallel pages."""
        output_dir.mkdir(parents=True, exist_ok=True)

        valid_orders = [o for o in orders if o.amount > 0]
        total = len(valid_orders)

        if total == 0:
            return

        pages = [context.new_page() for _ in range(min(self.PARALLEL_PAGES, total))]

        try:
            saved_count = 0
            for batch_start in range(0, total, self.PARALLEL_PAGES):
                batch = valid_orders[batch_start:batch_start + self.PARALLEL_PAGES]

                # Start navigation on all pages in the batch
                for page, order in zip(pages, batch):
                    invoice_url = self.AMAZON_INVOICE_URL_TEMPLATE.format(order_id=order.order_id)
                    page.goto(invoice_url)

                # Wait and save PDF for each page in the batch
                for page, order in zip(pages, batch):
                    saved_count += 1
                    # typer.echo is CLI concern, ideally involve a callback or logging. 
                    # For now keep simple print or omit.
                    print(f"PDF保存中... [{saved_count}/{total}] {order.order_id}")

                    output_path = output_dir / f"{self.name}_{order.date.isoformat()}_{order.order_id}.pdf"
                    page.wait_for_load_state("domcontentloaded")
                    try:
                        page.wait_for_selector("h1:has-text('領収書')", timeout=self.INVOICE_SELECTOR_TIMEOUT_MS)
                    except PlaywrightTimeout:
                        print(f"  領収書ページ読み込みタイムアウト: {order.order_id}")
                        continue

                    page.pdf(
                        path=output_path,
                        format="A4",
                        print_background=True,
                        margin=self.PDF_MARGIN,
                    )
        finally:
            for page in pages:
                page.close()

    def _extract_order_data(self, card) -> dict | None:
        """Extract order data from an order card element."""
        result = card.evaluate("""(card) => {
            // Find date: look for "注文日" label, then get value from next row
            const dateLabel = Array.from(card.querySelectorAll('span')).find(
                el => el.textContent.trim() === '注文日'
            );
            if (!dateLabel) return null;

            const dateLabelRow = dateLabel.closest('.a-row');
            if (!dateLabelRow) return null;

            const dateValueRow = dateLabelRow.nextElementSibling;
            if (!dateValueRow) return null;

            const dateSpan = dateValueRow.querySelector('span.aok-break-word');
            if (!dateSpan) return null;

            const dateText = dateSpan.textContent.trim();

            // Find amount: look for "合計" label, then get value from next row
            const amountLabel = Array.from(card.querySelectorAll('span')).find(
                el => el.textContent.trim() === '合計'
            );
            let amountText = '0';
            if (amountLabel) {
                const amountLabelRow = amountLabel.closest('.a-row');
                if (amountLabelRow) {
                    const amountValueRow = amountLabelRow.nextElementSibling;
                    if (amountValueRow) {
                        const amountSpan = amountValueRow.querySelector('span.aok-break-word');
                        if (amountSpan) {
                            amountText = amountSpan.textContent.trim();
                        }
                    }
                }
            }

            // Find order ID
            const orderIdElem = card.querySelector('.yohtmlc-order-id span[dir="ltr"]');
            if (!orderIdElem) return null;

            const orderId = orderIdElem.textContent.trim();

            return { dateText, orderId, amountText };
        }""")

        return result

    def _parse_date(self, date_str: str) -> date | None:
        """Parse a Japanese date string."""
        date_str = date_str.strip()
        match = re.match(r"(\d+)年(\d+)月(\d+)日", date_str)
        if not match:
            return None

        year, month, day = map(int, match.groups())
        return date(year, month, day)

    def _parse_amount(self, amount_str: str) -> int:
        """Parse an amount string to integer."""
        # Remove yen symbols (half-width ¥ and full-width ￥), commas, and whitespace
        cleaned = re.sub(r"[¥￥,\s]", "", amount_str)
        try:
            return int(cleaned)
        except ValueError:
            return 0
