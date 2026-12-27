"""Lightweight local web server for browsing, filtering, and recategorizing transactions."""

import argparse
import sqlite3
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from categorizer import recategorize_by_ids, recategorize_by_keyword
from db import DEFAULT_DB_PATH, get_connection, init_db
from db.analytics import (
    get_annual_spending_by_biller,
    get_annual_usage_by_meter,
    get_available_transaction_years,
    get_monthly_cash_flow,
    get_spending_by_category,
)
from web.bills_queries import (
    list_biller_names,
    list_meters_summary,
    query_bills_with_readings,
    query_monthly_biller_series,
    query_readings_by_bill_ids,
    update_bill_record,
    update_meter_label,
    update_meter_reading_value,
)
from web.bills_template import render_bills_page
from web.dashboard_template import render_dashboard_page
from web.tx_template import render_categorizer_page


def _get_category_paths(conn: sqlite3.Connection) -> list[str]:
    """Return sorted list of full 'Primary' and 'Primary/Subcategory' paths.

    Args:
        conn: Active SQLite database connection.

    Returns:
        Alphabetically sorted list of category paths.
    """
    rows = conn.execute(
        """
        SELECT
            CASE
                WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
                ELSE c.name
            END AS full_path
        FROM categories c
        LEFT JOIN categories p ON c.parent_id = p.id
        ORDER BY full_path
        """
    ).fetchall()
    return [row["full_path"] for row in rows]


def _query_transactions(
    conn: sqlite3.Connection,
    search: str = "",
    category: str = "",
    account: str = "",
    year: str = "",
    month: str = "",
    limit: int = 150,
) -> list[sqlite3.Row]:
    """Query transactions filtered by search text, category path, account, and year.

    Args:
        conn: Active SQLite database connection.
        search: Case-insensitive merchant/description substring filter.
        category: Case-insensitive category path substring filter.
        account: Case-insensitive institution or account number substring filter.
        year: Optional 4-digit year filter (e.g., '2025').
        limit: Maximum number of rows to return.

    Returns:
        List of matching sqlite3.Row records sorted newest first.
    """
    full_cat_expr = """
        CASE
            WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
            ELSE COALESCE(c.name, 'Uncategorized')
        END
    """
    sql = f"""
        SELECT
            t.id,
            t.transaction_date AS "transaction_date [DATE]",
            bl.name || ' (' || a.number || ')' AS account_label,
            {full_cat_expr} AS category_path,
            t.description,
            t.amount AS "amount [DECIMAL]",
            linked_bl.name AS linked_biller
        FROM transactions t
        JOIN accounts a ON t.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        LEFT JOIN categories c ON t.category_id = c.id
        LEFT JOIN categories p ON c.parent_id = p.id
        LEFT JOIN bills b ON t.bill_id = b.id
        LEFT JOIN accounts ba ON b.account_id = ba.id
        LEFT JOIN billers linked_bl ON ba.biller_id = linked_bl.id
        WHERE 1 = 1
    """
    params: list[str | int] = []

    if search:
        sql += " AND LOWER(t.description) LIKE LOWER(?)"
        params.append(f"%{search}%")
    if category:
        sql += (
            f" AND (LOWER({full_cat_expr}) = LOWER(?) "
            f"OR LOWER({full_cat_expr}) LIKE LOWER(?))"
        )
        params.extend([category, f"{category}/%"])
    if account:
        sql += " AND LOWER(bl.name || ' ' || a.number) LIKE LOWER(?)"
        params.append(f"%{account}%")
    if year:
        sql += " AND strftime('%Y', t.transaction_date) = ?"
        params.append(year)
    if month:
        sql += " AND strftime('%Y-%m', t.transaction_date) = ?"
        params.append(month)

    sql += " ORDER BY t.transaction_date DESC, t.id DESC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


class ThreadedBillServer(ThreadingHTTPServer):
    """Multi-threaded HTTP server that prevents single-connection stalls."""

    daemon_threads = True
    allow_reuse_address = True


def _render_bills_view(
    conn: sqlite3.Connection,
    biller: str = "",
    year: str = "",
    month: str = "",
    banner: str = "",
) -> str:
    """Fetch bills, chart series, and meters and render the /bills HTML page."""
    has_drilldown = bool(biller or year or month)
    bills = (
        query_bills_with_readings(conn, biller=biller, year=year, month=month)
        if has_drilldown
        else []
    )
    bill_ids = [row["bill_id"] for row in bills]
    readings_by_bill = query_readings_by_bill_ids(conn, bill_ids)
    meters = list_meters_summary(conn)
    biller_names = list_biller_names(conn)
    chart_months, chart_series = query_monthly_biller_series(
        conn, biller=biller, year=year
    )
    return render_bills_page(
        bills=bills,
        readings_by_bill=readings_by_bill,
        meters=meters,
        biller_names=biller_names,
        chart_months=chart_months,
        chart_series=chart_series,
        biller_filter=biller,
        year_filter=year,
        month_filter=month,
        banner=banner,
    )


def serve_web_ui(db_path: Path, host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the local HTTP server for browsing and recategorizing transactions.

    Args:
        db_path: Path to the SQLite database file.
        host: Network interface to bind (default: '127.0.0.1').
        port: TCP port to listen on (default: 8000).
    """
    init_db(db_path)

    class Handler(BaseHTTPRequestHandler):
        """HTTP request handler for GET filtering and POST bulk recategorization."""

        def _send_html(self, page: str) -> None:
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net/npm/chart.js@4.6.4/dist/chart.umd.min.js; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'none'; "
                "frame-ancestors 'none';",
            )
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            
            if parsed.path == "/bills":
                biller = qs.get("biller", [""])[0]
                year = qs.get("year", [""])[0]
                month = qs.get("month", [""])[0]
                with closing(get_connection(db_path)) as conn:
                    page = _render_bills_view(conn, biller=biller, year=year, month=month)
                self._send_html(page)
                return

            if parsed.path == "/transactions":
                search = qs.get("search", [""])[0]
                category = qs.get("category", [""])[0]
                account = qs.get("account", [""])[0]
                year = qs.get("year", [""])[0]
                month = qs.get("month", [""])[0]

                with closing(get_connection(db_path)) as conn:
                    rows = _query_transactions(
                        conn, search, category, account, year, month
                    )
                    categories = _get_category_paths(conn)
                    page = render_categorizer_page(
                        rows, categories, search, category, account, year, month
                    )
                self._send_html(page)
                return

            raw_year = qs.get("year", [None])[0]
            exclude_mortgage = qs.get("exclude_mortgage", [""])[0] == "1"

            with closing(get_connection(db_path)) as conn:
                available_years = get_available_transaction_years(conn)
                current_year = str(date.today().year)

                if raw_year == "ALL":
                    selected_year = ""
                elif raw_year:
                    selected_year = raw_year
                elif current_year in available_years:
                    selected_year = current_year
                elif available_years:
                    selected_year = available_years[0]
                else:
                    selected_year = ""

                year_arg = selected_year or None
                cashflow = get_monthly_cash_flow(
                    conn,
                    year_filter=year_arg,
                    exclude_mortgage=exclude_mortgage,
                )
                primary_cats = get_spending_by_category(
                    conn,
                    year_filter=year_arg,
                    group_by_primary=True,
                    exclude_mortgage=exclude_mortgage,
                )
                sub_cats = get_spending_by_category(
                    conn,
                    year_filter=year_arg,
                    group_by_primary=False,
                    exclude_mortgage=exclude_mortgage,
                )
                annual_bills = get_annual_spending_by_biller(conn)
                annual_usage = get_annual_usage_by_meter(conn)
                if selected_year:
                    annual_bills = [r for r in annual_bills if r.year == selected_year]
                    annual_usage = [r for r in annual_usage if r.year == selected_year]

                page = render_dashboard_page(
                    cashflow,
                    primary_cats,
                    sub_cats,
                    annual_bills,
                    annual_usage,
                    available_years,
                    selected_year,
                    exclude_mortgage,
                )
            self._send_html(page)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            form = parse_qs(self.rfile.read(length).decode("utf-8"))
            parsed = urlparse(self.path)
            
            if parsed.path.startswith("/bills/"):
                biller = form.get("biller", [""])[0]
                year = form.get("year", [""])[0]
                with closing(get_connection(db_path)) as conn:
                    try:
                        if parsed.path == "/bills/update-bill":
                            update_bill_record(
                                conn,
                                bill_id=int(form["bill_id"][0]),
                                start_date_str=form.get("start_date", [""])[0],
                                end_date_str=form["end_date"][0],
                                due_date_str=form.get("due_date", [""])[0],
                                amount_due_str=form["amount_due"][0],
                            )
                            msg = f"Updated bill #{form['bill_id'][0]}."
                        elif parsed.path == "/bills/update-reading":
                            update_meter_reading_value(
                                conn,
                                reading_id=int(form["reading_id"][0]),
                                usage_str=form["usage"][0],
                            )
                            msg = f"Updated meter reading #{form['reading_id'][0]}."
                        elif parsed.path == "/bills/update-meter":
                            update_meter_label(
                                conn,
                                meter_id=int(form["meter_id"][0]),
                                label=form.get("label", [""])[0],
                            )
                            msg = f"Updated meter #{form['meter_id'][0]} label."
                        else:
                            msg = "Unknown bills action."
                    except (KeyError, ValueError) as exc:
                        msg = f"Invalid input: {exc}"

                    page = _render_bills_view(
                        conn, biller=biller, year=year, banner=msg
                    )
                self._send_html(page)
                return

            new_cat = form.get("new_category", [""])[0].strip()
            tx_ids = [int(x) for x in form.get("tx_id", []) if x.isdigit()]
            save_rule = "save_rule" in form
            search = form.get("search", [""])[0]
            category = form.get("category", [""])[0]
            account = form.get("account", [""])[0]
            year = form.get("year", [""])[0]
            month = form.get("month", [""])[0]

            with closing(get_connection(db_path)) as conn:
                if new_cat and tx_ids:
                    updated = recategorize_by_ids(conn, tx_ids, new_cat)
                    if save_rule and search.strip():
                        recategorize_by_keyword(
                            conn, search.strip(), new_cat, save_rule=True
                        )
                        msg = (
                            f"Updated {updated} row(s) to '{new_cat}' "
                            f"and saved keyword rule '{search.strip()}'."
                        )
                    else:
                        msg = f"Updated {updated} checked row(s) to '{new_cat}'."
                else:
                    msg = "Select at least one checkbox and enter a category."

                rows = _query_transactions(conn, search, category, account, year, month)
                categories = _get_category_paths(conn)
                page = render_categorizer_page(
                    rows, categories, search, category, account, year, month, banner=msg
                )
            self._send_html(page)

        def log_message(self, format: str, *args: object) -> None:
            """Silence noisy per-request console logs."""

    server = ThreadedBillServer((host, port), Handler)
    print(f"Web UI running at http://{host}:{port}  (Press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Web UI.")
        server.server_close()


def main() -> None:
    """Parse CLI arguments and launch the local Web UI."""
    parser = argparse.ArgumentParser(description="Launch Bill Collector local Web UI.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    serve_web_ui(args.db, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
