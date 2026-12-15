"""CLI and interactive helpers for recategorizing transactions and saving keyword rules."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from db import DEFAULT_DB_PATH, get_connection, init_db
from db.categories import delete_category, get_or_create_category


def list_all_categories(conn: sqlite3.Connection) -> None:
    """Print all primary and sub-categories in an indented hierarchy with counts.

    Args:
        conn: Active SQLite database connection.
    """
    rows = conn.execute(
        """
        SELECT
            c.id,
            c.name,
            c.parent_id,
            p.name AS parent_name,
            c.is_transfer,
            COUNT(t.id) AS tx_count
        FROM categories c
        LEFT JOIN categories p ON c.parent_id = p.id
        LEFT JOIN transactions t ON t.category_id = c.id
        GROUP BY c.id
        ORDER BY COALESCE(p.name, c.name), c.parent_id IS NOT NULL, c.name
        """
    ).fetchall()

    if not rows:
        print("No categories found in database.")
        return

    print("\n=== SPENDING & INCOME CATEGORIES ===")
    for row in rows:
        tag = " [Transfer]" if row["is_transfer"] else ""
        if row["parent_id"] is None:
            print(f"  {row['name']}{tag} ({row['tx_count']} direct txns)")
        else:
            print(f"    └─ {row['name']}{tag} ({row['tx_count']} txns)")
    print()


def inspect_category_transactions(
    conn: sqlite3.Connection, category_query: str, limit: int = 50
) -> None:
    """Display an aligned table of transactions belonging to a matching category.

    Args:
        conn: Active SQLite database connection.
        category_query: Exact or partial case-insensitive category name to inspect.
        limit: Maximum number of transactions to display (default: 50).
    """
    cleaned = category_query.strip()
    if not cleaned:
        print("[INFO] No category entered.")
        return

    rows = conn.execute(
        """
        SELECT
            t.transaction_date AS "transaction_date [DATE]",
            CASE
                WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
                ELSE COALESCE(c.name, 'Uncategorized')
            END AS category_name,
            t.description AS description,
            t.amount AS "amount [DECIMAL]",
            bl.name AS linked_biller
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.id
        LEFT JOIN categories p ON c.parent_id = p.id
        LEFT JOIN bills b ON t.bill_id = b.id
        LEFT JOIN accounts ba ON b.account_id = ba.id
        LEFT JOIN billers bl ON ba.biller_id = bl.id
        WHERE LOWER(
            CASE
                WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
                ELSE COALESCE(c.name, 'Uncategorized')
            END
        ) LIKE LOWER(?)
        ORDER BY t.transaction_date DESC, t.id DESC
        """,
        (f"%{cleaned}%",),
    ).fetchall()

    if not rows:
        print(f"[INFO] No transactions found for category matching '{cleaned}'.")
        return

    total_amount = sum((row["amount"] for row in rows), start=0)
    shown_rows = rows[:limit]

    headers = ["Date", "Category", "Description", "Amount", "Linked Bill"]
    table_rows: list[list[str]] = []
    for row in shown_rows:
        amt = row["amount"]
        sign = "+" if amt >= 0 else "-"
        desc = row["description"]
        if len(desc) > 48:
            desc = desc[:45] + "..."
        table_rows.append(
            [
                str(row["transaction_date"]),
                row["category_name"],
                desc,
                f"{sign}${abs(amt):,.2f}",
                row["linked_biller"] or "-",
            ]
        )

    widths = [len(h) for h in headers]
    for tr in table_rows:
        for idx, cell in enumerate(tr):
            widths[idx] = max(widths[idx], len(cell))

    def fmt(cells: list[str]) -> str:
        parts = [
            cell.rjust(widths[i]) if i == 3 else cell.ljust(widths[i])
            for i, cell in enumerate(cells)
        ]
        return "  " + " | ".join(parts)

    print(f"\n=== TRANSACTIONS IN CATEGORY '{cleaned}' ({len(rows)} total) ===")
    print(fmt(headers))
    print("  " + "-+-".join("-" * w for w in widths))
    for tr in table_rows:
        print(fmt(tr))

    if len(rows) > limit:
        print(f"\n  (Showing {limit} of {len(rows)} matching transactions)")

    net_sign = "+" if total_amount >= 0 else "-"
    print(f"\n  Net Category Total ({len(rows)} txns): {net_sign}${abs(total_amount):,.2f}\n")

def preview_matching_transactions(
    conn: sqlite3.Connection, keyword: str
) -> list[sqlite3.Row]:
    """Return transactions whose description contains keyword (case-insensitive).

    Args:
        conn: Active SQLite database connection.
        keyword: Substring to search for in transaction descriptions.

    Returns:
        List of matching sqlite3.Row records with full Primary/Subcategory paths.
    """
    return conn.execute(
        """
        SELECT
            t.id,
            t.transaction_date,
            t.description,
            t.amount AS "amount [DECIMAL]",
            CASE
                WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
                ELSE COALESCE(c.name, 'Uncategorized')
            END AS current_category
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.id
        LEFT JOIN categories p ON c.parent_id = p.id
        WHERE LOWER(t.description) LIKE LOWER(?)
        ORDER BY t.transaction_date DESC
        """,
        (f"%{keyword.strip()}%",),
    ).fetchall()

def recategorize_by_keyword(
    conn: sqlite3.Connection,
    keyword: str,
    new_category_name: str,
    save_rule: bool = True,
) -> int:
    """Update category_id for all transactions matching keyword and optionally save a rule.

    Args:
        conn: Active SQLite database connection.
        keyword: Case-insensitive substring to match in transaction descriptions.
        new_category_name: Target category name (created if it does not yet exist).
        save_rule: When True, saves the keyword -> category mapping for future imports.

    Returns:
        The number of existing transaction rows updated.
    """
    cleaned_keyword = keyword.strip()
    if not cleaned_keyword:
        raise ValueError("Keyword cannot be empty.")

    with conn:
        target_cat = get_or_create_category(conn, new_category_name.strip())
        assert target_cat.id is not None

        cursor = conn.execute(
            """
            UPDATE transactions
            SET category_id = ?
            WHERE LOWER(description) LIKE LOWER(?)
            """,
            (target_cat.id, f"%{cleaned_keyword}%"),
        )
        updated_count = cursor.rowcount

        if save_rule:
            conn.execute(
                """
                INSERT INTO category_rules (keyword, category_id)
                VALUES (?, ?)
                ON CONFLICT(keyword) DO UPDATE SET category_id = excluded.category_id
                """,
                (cleaned_keyword.lower(), target_cat.id),
            )

    print(
        f"[OK] Updated {updated_count} transaction(s) matching '{cleaned_keyword}' "
        f"to '{target_cat.name}'."
    )
    if save_rule:
        print("[OK] Saved auto-categorization rule for future imports.")

    return updated_count


def recategorize_by_ids(
    conn: sqlite3.Connection,
    transaction_ids: list[int],
    new_category_name: str,
) -> int:
    """Update category_id for a specific list of transaction primary keys.

    Does not create a keyword rule since only selected rows are being updated.

    Args:
        conn: Active SQLite database connection.
        transaction_ids: List of transactions.id integers to update.
        new_category_name: Target category name (created if it does not yet exist).

    Returns:
        The number of transaction rows updated.
    """
    if not transaction_ids:
        return 0

    with conn:
        target_cat = get_or_create_category(conn, new_category_name.strip())
        assert target_cat.id is not None

        placeholders = ", ".join("?" for _ in transaction_ids)
        cursor = conn.execute(
            f"UPDATE transactions SET category_id = ? WHERE id IN ({placeholders})",
            [target_cat.id, *transaction_ids],
        )
        updated_count = cursor.rowcount

    print(
        f"[OK] Updated {updated_count} selected transaction(s) to '{target_cat.name}'."
    )
    return updated_count


def resolve_category_override(
    conn: sqlite3.Connection, description: str
) -> int | None:
    """Look up a user-defined category_id override matching description, if any.

    Args:
        conn: Active SQLite database connection.
        description: Raw merchant/transaction description string.

    Returns:
        Matching category_id if a saved rule matches, otherwise None.
    """
    rows = conn.execute(
        """
        SELECT keyword, category_id
        FROM category_rules
        ORDER BY LENGTH(keyword) DESC
        """
    ).fetchall()

    lowered = description.lower()
    for row in rows:
        if row["keyword"] in lowered:
            return int(row["category_id"])
    return None

def main() -> None:
    """Parse CLI arguments to list categories or recategorize matching transactions."""
    parser = argparse.ArgumentParser(
        description="Recategorize transactions by keyword and manage category rules."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite database file (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--keyword",
        type=str,
        default=None,
        help="Substring to match in descriptions (e.g., 'GOOGLE *FI').",
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="New category name to assign (e.g., 'Utilities/Phone').",
    )
    parser.add_argument(
        "--no-rule",
        action="store_true",
        help="Update existing records without saving a rule for future imports.",
    )
    parser.add_argument(
        "--inspect",
        type=str,
        default=None,
        help="List all transactions under a matching category name (e.g., 'Utilities/Phone').",
    )
    parser.add_argument(
        "--delete-category",
        type=str,
        default=None,
        help="Delete an unused category by path (e.g., 'Shopping/Typo').",
    )
    args = parser.parse_args()

    init_db(args.db)
    with closing(get_connection(args.db)) as conn:
        if args.inspect:
            inspect_category_transactions(conn, args.inspect)
        elif args.delete_category:
            try:
                if delete_category(conn, args.delete_category):
                    print(f"[OK] Deleted unused category '{args.delete_category}'.")
                else:
                    print(f"[INFO] Category '{args.delete_category}' not found.")
            except ValueError as exc:
                print(f"[ERR] {exc}")
        elif args.keyword and args.category:
            recategorize_by_keyword(
                conn,
                args.keyword,
                args.category,
                save_rule=not args.no_rule,
            )
        elif args.keyword or args.category:
            parser.error("Both --keyword and --category must be provided together.")
        else:
            list_all_categories(conn)


if __name__ == "__main__":
    main()
