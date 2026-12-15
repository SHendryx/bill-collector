"""Lightweight local web server for browsing, filtering, and recategorizing transactions."""

import argparse
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from categorizer import recategorize_by_ids, recategorize_by_keyword
from db import DEFAULT_DB_PATH, get_connection, init_db
from web_templates import render_categorizer_page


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
        sql += f" AND LOWER({full_cat_expr}) LIKE LOWER(?)"
        params.append(f"%{category}%")
    if account:
        sql += " AND LOWER(bl.name || ' ' || a.number) LIKE LOWER(?)"
        params.append(f"%{account}%")
    if year:
        sql += " AND strftime('%Y', t.transaction_date) = ?"
        params.append(year)

    sql += " ORDER BY t.transaction_date DESC, t.id DESC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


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
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            qs = parse_qs(urlparse(self.path).query)
            search = qs.get("search", [""])[0]
            category = qs.get("category", [""])[0]
            account = qs.get("account", [""])[0]
            year = qs.get("year", [""])[0]

            with closing(get_connection(db_path)) as conn:
                rows = _query_transactions(conn, search, category, account, year)
                categories = _get_category_paths(conn)
                page = render_categorizer_page(
                    rows, categories, search, category, account, year
                )
            self._send_html(page)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            form = parse_qs(self.rfile.read(length).decode("utf-8"))

            new_cat = form.get("new_category", [""])[0].strip()
            tx_ids = [int(x) for x in form.get("tx_id", []) if x.isdigit()]
            save_rule = "save_rule" in form
            search = form.get("search", [""])[0]
            category = form.get("category", [""])[0]
            account = form.get("account", [""])[0]
            year = form.get("year", [""])[0]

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

                rows = _query_transactions(conn, search, category, account, year)
                categories = _get_category_paths(conn)
                page = render_categorizer_page(
                    rows, categories, search, category, account, year, banner=msg
                )
            self._send_html(page)

        def log_message(self, format: str, *args: object) -> None:
            """Silence noisy per-request console logs."""

    server = HTTPServer((host, port), Handler)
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
