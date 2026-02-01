"""Mobile Suica (モバイルSuica) service implementation.

Fetches ご利用明細書(領収書) from https://www.mobilesuica.com/kh/ph/RefundHistory.aspx
"""

import re
from datetime import date
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, TimeoutError as PlaywrightTimeout

from src.models import Order
from src.services.base import ServiceBase


class MobilesuicaService(ServiceBase):
    """Mobile Suica ご利用明細書(領収書) service implementation."""

    BASE_URL = "https://www.mobilesuica.com"
    # 会員メニュートップ（ここを経由しないと RefundHistory が RequestCheck.html に飛ぶ）
    MEMBER_MENU_TOP_URL = "https://www.mobilesuica.com/cm/lb/"
    REFUND_HISTORY_URL = "https://www.mobilesuica.com/kh/ph/RefundHistory.aspx"

    # Selectors from DOM: date range form and receipt list table
    FORM_TIMEOUT_MS = 25000
    PDF_MARGIN = {"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"}

    @property
    def name(self) -> str:
        return "mobilesuica"

    @property
    def login_url(self) -> str:
        return self.BASE_URL

    @property
    def post_login_url(self) -> str | None:
        """ログイン後に会員メニュートップを開いてからセッションを保存する。"""
        return self.MEMBER_MENU_TOP_URL

    def _debug_log(self, msg: str) -> None:
        """--debug 時のみ [mobilesuica][DEBUG] を出力する。"""
        if getattr(self, "debug", False):
            print(f"[mobilesuica][DEBUG] {msg}")

    def check_session(self, context: BrowserContext) -> bool:
        """Check if the session is valid (can access RefundHistory page)."""
        page = context.new_page()
        try:
            # 会員メニュートップ経由でないと RefundHistory が「該当するページが見つかりません」になる
            page.goto(self.MEMBER_MENU_TOP_URL)
            page.wait_for_load_state("networkidle")
            page.goto(self.REFUND_HISTORY_URL)
            page.wait_for_load_state("networkidle")

            # Logged-in: date range form (setTable) is present
            try:
                page.wait_for_selector(
                    "table.setTable select[name='selMonthF']",
                    timeout=self.FORM_TIMEOUT_MS,
                )
                return True
            except PlaywrightTimeout:
                pass
            return False
        except Exception:
            return False
        finally:
            page.close()

    def scrape_orders(
        self, page: Page, start_date: date, end_date: date
    ) -> list[Order]:
        """Scrape ご利用明細書 list from RefundHistory.aspx and return orders.

        手動で領収書ページを開いている場合はナビをスキップし、そのまま日付選択・一覧取得を行う。
        """
        # 既に領収書ページ（日付選択フォームあり）ならナビをスキップ（手動遷移後のケース）
        try:
            page.wait_for_selector(
                "table.setTable select[name='selMonthF']",
                timeout=5000,
            )
        except PlaywrightTimeout:
            pass
        else:
            # フォームが見つかったのでこのページで日付設定・取得
            return self._scrape_orders_on_page(page, start_date, end_date)

        # 自動遷移を試行（セッションから開き直す場合）
        page.goto(self.MEMBER_MENU_TOP_URL)
        page.wait_for_load_state("networkidle")
        page.goto(self.REFUND_HISTORY_URL)
        page.wait_for_load_state("networkidle")

        try:
            page.wait_for_selector(
                "table.setTable select[name='selMonthF']",
                timeout=self.FORM_TIMEOUT_MS,
            )
        except PlaywrightTimeout:
            body = page.content()
            if "ご利用いただけません" in body or "正しく表示され" in body:
                raise Exception(
                    "[mobilesuica] この端末ではサイトが利用できないと表示されています。"
                    " ブラウザを表示して実行しているか確認してください（ヘッドレスではブロックされる場合があります）。"
                )
            if "該当するページが見つかりません" in body or "RequestCheck" in page.url:
                raise Exception(
                    "[mobilesuica] 会員メニュートップを経由せずにアクセスしたため、ページが見つかりません。"
                    " ログイン後は会員メニュートップへ遷移してから Enter を押すか、再度お試しください。"
                )
            raise Exception("[mobilesuica] セッション期限切れ、またはページが読み込めません。")

        return self._scrape_orders_on_page(page, start_date, end_date)

    def _scrape_orders_on_page(
        self, page: Page, start_date: date, end_date: date
    ) -> list[Order]:
        """領収書ページ（日付選択フォーム表示済み）で日付を設定し一覧をパースする。"""
        month_f_value = f"{start_date.year}/{start_date.month} {start_date.year}/{start_date.month}"
        day_f_value = f"{start_date.day} {start_date.day}"
        month_t_value = f"{end_date.year}/{end_date.month} {end_date.year}/{end_date.month}"
        day_t_value = f"{end_date.day} {end_date.day}"

        page.select_option("select[name='selMonthF']", value=month_f_value)
        page.select_option("select[name='selDayF']", value=day_f_value)
        page.select_option("select[name='selMonthT']", value=month_t_value)
        page.select_option("select[name='seldayT']", value=day_t_value)

        page.click("input[type='submit'][name='HYOUJI'][value='表示']")
        page.wait_for_load_state("networkidle")

        orders: list[Order] = []
        # 領収書一覧のテーブルに限定（ヘッダーに「ご利用明細書」があるテーブルのみ）
        tables_with_label = page.locator("table").filter(has_text="ご利用明細書")
        tables_count = tables_with_label.count()
        self._debug_log(f"「ご利用明細書」を含む table の数: {tables_count}")

        # 2つある場合は一覧用テーブルが後ろにある想定で .last を使用（.first はフォーム用テーブルの場合あり）
        list_table = tables_with_label.last if tables_count > 1 else tables_with_label.first
        table_handle = list_table.element_handle()

        if table_handle:
            row_trs = table_handle.query_selector_all(
                "tbody tr:not(.NoLine):has(td.printingBut)"
            )
            self._debug_log(f"テーブル取得: ご利用明細書テーブル内の行を使用 (table={'last' if tables_count > 1 else 'first'})")
        else:
            row_trs = page.query_selector_all(
                "table tbody tr:not(.NoLine):has(td.printingBut)"
            )
            self._debug_log("テーブル取得: element_handle が None のためページ全体から取得")

        self._debug_log(f"tr 要素数（td.printingBut を持つ行）: {len(row_trs)}")

        for idx, tr in enumerate(row_trs):
            try:
                tr_class = tr.get_attribute("class") or ""
                date_tds = tr.query_selector_all("td.whtbg[align='center'] font.sl")
                proc_date_str: str | None = None
                for td in date_tds:
                    t = td.inner_text().strip()
                    if re.match(r"^\d{2}/\d{2}/\d{2}$", t):
                        proc_date_str = t
                        break
                if not proc_date_str:
                    self._debug_log(f"行 idx={idx} class={tr_class!r}: 処理日形式の cell なし、スキップ")
                    continue

                y, m, d = proc_date_str.split("/")
                order_date = date(2000 + int(y), int(m), int(d))
                if not (start_date <= order_date <= end_date):
                    self._debug_log(f"行 idx={idx} 処理日={proc_date_str}: 期間外のためスキップ")
                    continue

                content_li = tr.query_selector("td.type ul li.list_title")
                amount = self._parse_amount(content_li.inner_text()) if content_li else 0

                print_btn = tr.query_selector("td.printingBut button[name='Use_SF'], td.printingBut button[name='Use_Teiki'], td.printingBut button[value='印刷']")
                if not print_btn:
                    print_btn = tr.query_selector("td.printingBut button")
                is_disabled = print_btn and "disableButton" in (print_btn.get_attribute("class") or "")
                btn_id = print_btn.get_attribute("id") if print_btn else ""
                btn_name = print_btn.get_attribute("name") if print_btn else ""

                if idx <= 1:
                    td_count = len(tr.query_selector_all("td"))
                    try:
                        tr_html = tr.evaluate("el => el.outerHTML").strip()
                        tr_preview = tr_html[:400] + "..." if len(tr_html) > 400 else tr_html
                        self._debug_log(f"行 idx={idx} HTML(td数={td_count} btn_id={btn_id!r} name={btn_name!r}): {tr_preview!r}")
                    except Exception as e:
                        self._debug_log(f"行 idx={idx} HTML取得失敗(td数={td_count}): {e}")

                self._debug_log(f"行 idx={idx} 処理日={proc_date_str} 金額={amount} 印刷={'不可' if is_disabled else '可'} → 注文に追加")
                order_id = f"{order_date.isoformat()}_{idx}"
                orders.append(
                    Order(
                        date=order_date,
                        order_id=order_id,
                        amount=amount,
                        service=self.name,
                        receipt_url=None if is_disabled else str(idx),
                    )
                )
            except Exception as e:
                self._debug_log(f"行 idx={idx} 解析失敗: {e}")
                continue

        self._debug_log(f"取得件数: {len(orders)} 件")
        return orders

    def save_invoices(
        self,
        context: BrowserContext,
        orders: list[Order],
        output_dir: Path,
        **kwargs: object,
    ) -> None:
        """Open ご利用明細書 print view for each order and save as PDF.

        page= が渡された場合はそのページをそのまま使う（スクレイプ直後の一覧画面で印刷ボタンをクリック）。
        渡されない場合は新規ページで遷移を試みる（セッション利用時想定）。
        """
        to_save = [o for o in orders if o.service == self.name and o.receipt_url is not None]
        if not to_save:
            return

        output_dir.mkdir(parents=True, exist_ok=True)
        page = kwargs.get("page")
        own_page = False
        if page is None:
            page = context.new_page()
            own_page = True
            try:
                start_date = min(o.date for o in to_save)
                end_date = max(o.date for o in to_save)
                page.goto(self.MEMBER_MENU_TOP_URL)
                page.wait_for_load_state("networkidle")
                page.goto(self.REFUND_HISTORY_URL)
                page.wait_for_load_state("networkidle")
                page.wait_for_selector(
                    "table.setTable select[name='selMonthF']",
                    timeout=self.FORM_TIMEOUT_MS,
                )
                month_f_value = f"{start_date.year}/{start_date.month} {start_date.year}/{start_date.month}"
                day_f_value = f"{start_date.day} {start_date.day}"
                month_t_value = f"{end_date.year}/{end_date.month} {end_date.year}/{end_date.month}"
                day_t_value = f"{end_date.day} {end_date.day}"
                page.select_option("select[name='selMonthF']", value=month_f_value)
                page.select_option("select[name='selDayF']", value=day_f_value)
                page.select_option("select[name='selMonthT']", value=month_t_value)
                page.select_option("select[name='seldayT']", value=day_t_value)
                page.click("input[type='submit'][name='HYOUJI'][value='表示']")
                page.wait_for_load_state("networkidle")
            except Exception as e:
                print(f"[mobilesuica] 一覧ページを開けませんでした: {e}")
                if own_page:
                    page.close()
                return

        try:
            tables_with_label = page.locator("table").filter(has_text="ご利用明細書")
            tables_count = tables_with_label.count()
            list_table = tables_with_label.last if tables_count > 1 else tables_with_label.first
            table_handle = list_table.element_handle()
            if table_handle:
                row_trs = table_handle.query_selector_all(
                    "tbody tr:not(.NoLine):has(td.printingBut)"
                )
            else:
                row_trs = page.query_selector_all(
                    "table tbody tr:not(.NoLine):has(td.printingBut)"
                )

            for order in to_save:
                idx = int(order.receipt_url)
                if idx >= len(row_trs):
                    print(f"[mobilesuica] 行が見つかりません: {order.order_id}")
                    continue

                tr = row_trs[idx]
                btn = tr.query_selector("td.printingBut button[value='印刷']")
                if not btn:
                    btn = tr.query_selector("td.printingBut button")
                if not btn or "disableButton" in (btn.get_attribute("class") or ""):
                    print(f"[mobilesuica] 印刷不可: {order.order_id}")
                    continue

                print(f"[mobilesuica] PDF保存中... {order.order_id}")
                output_path = output_dir / f"{self.name}_{order.date.isoformat()}_{order.order_id.replace('/', '-')}.pdf"
                try:
                    # 印刷ボタンクリックでPDFダウンロードが開始される（新規ページは開かない）
                    with page.expect_download(timeout=60000) as download_info:
                        btn.click()
                    download = download_info.value
                    download.save_as(output_path)
                except Exception as e:
                    print(f"[mobilesuica] PDF保存失敗 {order.order_id}: {e}")

        finally:
            if own_page:
                page.close()

    def _parse_amount(self, text: str) -> int:
        """Parse amount from e.g. '入金（チャージ）額：10,000円' or '○○円'."""
        cleaned = re.sub(r"[^\d]", "", text)
        return int(cleaned) if cleaned else 0
