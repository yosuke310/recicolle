"""CLI entry point for Receipt Collection Automation."""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated

import typer
from playwright.sync_api import sync_playwright, Page, BrowserContext, TimeoutError as PlaywrightTimeout

from src.csv_exporter import export_csv
from src.models import Order
from src.services import ServiceBase, AmazonService, MobilesuicaService, NoteService
from src.session import get_session_path, session_exists

app = typer.Typer(help="各種サービスの注文履歴から請求書を自動取得")

OUTPUT_DIR = Path(__file__).parent.parent / "output"
INVOICES_DIR = OUTPUT_DIR / "invoices"
DEBUG_DIR = Path(__file__).parent.parent / "debug"


def parse_date_arg(value: str | None) -> date | None:
    """Parse a date argument string."""
    if value is None:
        return None
    return date.fromisoformat(value)


def get_default_date_range(
    start: date | None, end: date | None
) -> tuple[date, date]:
    """Get the date range with defaults applied."""
    end_date = end if end is not None else date.today()
    start_date = start if start is not None else end_date - timedelta(days=30)
    return start_date, end_date


@app.command()
def main(
    service: Annotated[
        str,
        typer.Option("--service", "-S", help="サービス名 (amazon, note, mobilesuica, all)"),
    ] = "all",
    start: Annotated[
        str | None,
        typer.Option("--start", "-s", help="開始日 (YYYY-MM-DD)。省略時は30日前"),
    ] = None,
    end: Annotated[
        str | None,
        typer.Option("--end", "-e", help="終了日 (YYYY-MM-DD)。省略時は今日"),
    ] = None,
    debug: Annotated[
        bool,
        typer.Option("--debug", "-d", help="デバッグログを出力する"),
    ] = False,
) -> None:
    """各サービスの注文履歴から請求書PDFとCSVを取得します。"""
    try:
        start_date_arg = parse_date_arg(start)
        end_date_arg = parse_date_arg(end)
    except ValueError as e:
        typer.echo(f"日付形式エラー: {e}", err=True)
        raise typer.Exit(1)

    start_date, end_date = get_default_date_range(start_date_arg, end_date_arg)
    if start_date > end_date:
        typer.echo(f"開始日({start_date})が終了日({end_date})より後です。", err=True)
        raise typer.Exit(1)

    typer.echo(f"期間: {start_date} 〜 {end_date}")
    
    # Select services
    services: list[ServiceBase] = []
    if service == "amazon" or service == "all":
        services.append(AmazonService())
    if service == "note" or service == "all":
        services.append(NoteService())
    if service == "mobilesuica" or service == "all":
        services.append(MobilesuicaService())

    if not services:
        typer.echo(f"不明なサービス: {service}", err=True)
        raise typer.Exit(1)

    for srv in services:
        srv.debug = debug  # デバッグログ用（mobilesuica 等で参照）

    all_orders: list[Order] = []

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    INVOICES_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        # 1. Ensure sessions（モバイルSuicaはセッションを使わない）
        for srv in services:
            if srv.name == "mobilesuica":
                continue
            session_path = get_session_path(srv.name)
            needs_login = False
            if session_exists(srv.name):
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(storage_state=str(session_path))
                if not srv.check_session(context):
                    needs_login = True
                browser.close()
            else:
                needs_login = True

            if needs_login:
                typer.echo(f"[{srv.name}] ログインが必要です。")
                browser = p.chromium.launch(headless=False)
                context = browser.new_context()
                page = context.new_page()
                page.goto(srv.login_url)
                typer.echo("ログイン完了後、Enterキーを押してください...")
                input()
                post_url = getattr(srv, "post_login_url", None)
                if post_url:
                    typer.echo(f"[{srv.name}] 会員メニューへ遷移してからセッションを保存します...")
                    page.goto(post_url)
                    page.wait_for_load_state("networkidle")
                session_path.parent.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=str(session_path))
                browser.close()
                typer.echo(f"[{srv.name}] セッションを保存しました。")

        # 2. Scrape & Save
        for srv in services:
            typer.echo(f"[{srv.name}] データ取得開始...")

            if srv.name == "mobilesuica":
                browser = p.chromium.launch(headless=False)
                context = browser.new_context()
                page = context.new_page()
                page.goto(srv.login_url)
                typer.echo(
                    "[mobilesuica] ログイン完了後、ブラウザで「ご利用明細書(領収書)」のページ"
                    "（日付・種別選択の画面）まで手動で遷移し、表示が完了したら Enter を押してください。"
                )
                input()
                try:
                    orders = srv.scrape_orders(page, start_date, end_date)
                    typer.echo(f"[{srv.name}] {len(orders)}件の注文が見つかりました。")
                    if orders:
                        srv.save_invoices(context, orders, INVOICES_DIR, page=page)
                        all_orders.extend(orders)
                except Exception as e:
                    typer.echo(f"[{srv.name}] エラー: {e}", err=True)
                finally:
                    browser.close()
                continue

            session_path = get_session_path(srv.name)
            headless = True
            browser = p.chromium.launch(headless=headless)
            context = browser.new_context(storage_state=str(session_path))
            page = context.new_page()

            try:
                orders = srv.scrape_orders(page, start_date, end_date)
                typer.echo(f"[{srv.name}] {len(orders)}件の注文が見つかりました。")
                if orders:
                    srv.save_invoices(context, orders, INVOICES_DIR)
                    all_orders.extend(orders)
            except Exception as e:
                typer.echo(f"[{srv.name}] エラー: {e}", err=True)
            finally:
                browser.close()

    # 3. Export CSV
    if all_orders:
        csv_filename = f"orders_{start_date}_{end_date}.csv"
        csv_path = OUTPUT_DIR / csv_filename
        export_csv(all_orders, csv_path)
        typer.echo(f"CSV出力: {csv_path}")
    else:
        typer.echo("出力対象のデータはありませんでした。")

    typer.echo("完了!")

if __name__ == "__main__":
    app()
