from datetime import date
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, TimeoutError as PlaywrightTimeout

from src.models import Order
from src.services.base import ServiceBase


class NoteService(ServiceBase):
    """note.com service implementation."""

    # Constants
    NOTE_HOME_URL = "https://note.com/login"
    NOTE_PURCHASES_URL = "https://note.com/settings/purchase_history"
    
    PDF_MARGIN = {"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"}

    @property
    def name(self) -> str:
        return "note"

    @property
    def login_url(self) -> str:
        return self.NOTE_HOME_URL

    def check_session(self, context: BrowserContext) -> bool:
        """Check if the session is valid.

        Returns:
            True if session is valid, False otherwise.
        """
        page = context.new_page()
        try:
            # Test if session is valid by navigating to purchases page
            page.goto(self.NOTE_PURCHASES_URL)
            page.wait_for_load_state("domcontentloaded")

            # If redirected to login, session is invalid
            if "login" in page.url:
                return False
            
            return True
        except Exception:
            return False
        finally:
            page.close()

    def scrape_orders(
        self, page: Page, start_date: date, end_date: date
    ) -> list[Order]:
        """Scrape orders from note.com purchase history."""
        # Check if we are logged in
        if "login" in page.url:
            raise Exception("[note] Session expired or not logged in.")

        # Identify months to scrape
        current_year, current_month = start_date.year, start_date.month
        target_months = []
        while (current_year, current_month) <= (end_date.year, end_date.month):
            target_months.append(f"{current_year}{current_month:02d}")
            current_month += 1
            if current_month > 12:
                current_month = 1
                current_year += 1

        orders = []
        for month_str in target_months:
            url = f"{self.NOTE_PURCHASES_URL}?date={month_str}"
            print(f"[note] Navigating to {url}")
            page.goto(url)
            
            # Wait for content
            try:
                page.wait_for_selector("ul.divide-y, .empty-state", timeout=5000)
            except PlaywrightTimeout:
                print(f"[note] Timeout waiting for content in {month_str}")
                continue

            items = page.query_selector_all("ul.divide-y > li")
            print(f"[note] Found {len(items)} items in {month_str}")

            for item in items:
                try:
                    # Title
                    title_elem = item.query_selector("h3 span")
                    title = title_elem.inner_text().strip() if title_elem else "Unknown"
                    
                    # Date
                    time_elem = item.query_selector("time")
                    if not time_elem:
                        continue
                    
                    dt_str = time_elem.get_attribute("datetime")
                    order_date = date.fromisoformat(dt_str.split(" ")[0])
                    
                    if not (start_date <= order_date <= end_date):
                        continue

                    # Amount
                    amount_elem = item.query_selector(".text-text-success")
                    amount_text = amount_elem.inner_text().strip() if amount_elem else "0"
                    amount = self._parse_amount(amount_text)
                    
                    # Order ID
                    link_elem = item.query_selector("a")
                    link = link_elem.get_attribute("href") if link_elem else ""
                    order_id = link.split("/")[-1] if link else f"note-{dt_str.replace(' ', 'T')}"

                    # Note that we don't extract receipt_url here to avoid slow UI interaction
                    # We mark it as potentially having a receipt if the menu button exists
                    has_menu = item.query_selector("button:has(svg[aria-label='その他'])") is not None
                    
                    orders.append(Order(
                        date=order_date,
                        order_id=order_id,
                        amount=amount,
                        service="note",
                        receipt_url="pending" if has_menu else None
                    ))
                    print(f"[note] Found order: {title} ({order_date}) - {amount}円")
                except Exception as e:
                    print(f"[note] Failed to parse item: {e}")
                    continue
                
        return orders

    def _parse_amount(self, text: str) -> int:
        """Parse amount string."""
        import re
        digits = re.sub(r"[^\d]", "", text)
        return int(digits) if digits else 0

    def save_invoices(
        self,
        context: BrowserContext,
        orders: list[Order],
        output_dir: Path,
        **kwargs: object,
    ) -> None:
        """Save invoice PDFs for note.com by clicking through the UI in parallel."""
        note_orders = [o for o in orders if o.service == "note" and o.receipt_url == "pending"]
        if not note_orders:
            return

        output_dir.mkdir(parents=True, exist_ok=True)
        page = context.new_page()
        
        # Group orders by month to minimize navigation
        from collections import defaultdict
        orders_by_month = defaultdict(list)
        for o in note_orders:
            orders_by_month[f"{o.date.year}{o.date.month:02d}"].append(o)

        # Since the main logic is sync but we want to handle background page loads,
        # we'll collect the "new page" objects and then process them.
        # Playwright Sync API doesn't support easy async concurrency within the same thread,
        # but loading multiple pages in the browser and then processing them sequentially 
        # is still significantly faster as the loads overlap.

        try:
            for month_str, month_orders in orders_by_month.items():
                url = f"{self.NOTE_PURCHASES_URL}?date={month_str}"
                print(f"[note] Navigating to {url} for receipt saving...")
                page.goto(url)
                page.wait_for_load_state("networkidle")

                pending_pages = []

                for order in month_orders:
                    print(f"[note] Triggering receipt for {order.order_id} ({order.date})...")
                    try:
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(300)

                        row = None
                        if "note-" not in order.order_id and order.order_id != "membership":
                            row = page.locator(f"li:has(a[href*='{order.order_id}'])").first
                        else:
                            date_str = order.date.isoformat()
                            row = page.locator(f"li:has(time[datetime^='{date_str}'])").first

                        if not row or row.count() == 0:
                            print(f"[note] Could not find row for {order.order_id}")
                            continue

                        row.scroll_into_view_if_needed()
                        menu_btn = row.locator("button:has(svg[aria-label='その他'])")
                        menu_btn.click(force=True)
                        page.wait_for_timeout(500)
                        
                        receipt_locator = page.locator("text=領収書").last
                        
                        try:
                            receipt_locator.wait_for(state="visible", timeout=30000)
                            
                            # We use a context manager to catch the new page without blocking the loop
                            with context.expect_page(timeout=60000) as new_page_info:
                                receipt_locator.click(force=True)
                            
                            receipt_page = new_page_info.value
                            # store the page and order for later PDF generation
                            pending_pages.append((order, receipt_page))
                            
                            # Cleanup UI state for next item quickly
                            page.keyboard.press("Escape")
                            page.wait_for_timeout(300)

                        except Exception as e:
                            print(f"[note] Failed to trigger '領収書' for {order.order_id}: {e}")
                            page.keyboard.press("Escape")

                    except Exception as e:
                        print(f"[note] Error triggering row for {order.order_id}: {e}")

                # Now process all triggered pages for this month
                # This is still sequential in the main thread but load overlapped in browser
                filename_counts = {}
                for p_order, p_page in pending_pages:
                    print(f"[note] Generating PDF for {p_order.order_id}...")
                    try:
                        p_page.wait_for_load_state("networkidle", timeout=60000)
                        
                        base_key = f"{p_order.date.isoformat()}_{p_order.order_id}"
                        count = filename_counts.get(base_key, 0) + 1
                        filename_counts[base_key] = count
                        
                        # Format filename: keep original if first, otherwise add _N
                        suffix = "" if count == 1 else f"_{count}"
                        filename = f"note_{base_key}{suffix}.pdf"
                        output_path = output_dir / filename
                        
                        p_page.pdf(path=str(output_path), margin=self.PDF_MARGIN, print_background=True)
                        print(f"[note] Saved: {filename}")
                    except Exception as e:
                        print(f"[note] Failed to generate PDF for {p_order.order_id}: {e}")
                    finally:
                        p_page.close()

        finally:
            page.close()
