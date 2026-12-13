"""CLI and interactive helpers for recategorizing transactions and saving keyword rules."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from db import DEFAULT_DB_PATH, get_connection, init_db
from db.categories import get_or_create_category, list_categories


def list_all_categories(conn: sqlite3.Connection) -> None:
    """Print all existing categories and their transaction counts.

    Args:
        conn: Active SQLite database connection.
    """
    rows = conn.execute(
        """
        SELECT
            c.id,
            c.name,
            c.is_transfer,
            COUNT(t.id) AS tx_count
        FROM categories c
        LEFT JOIN transactions t ON t.category_id = c.id
        GROUP BY c.id
        ORDER BY c.name
        """
    ).fetchall()

    if not rows:
        print("No categories found in database.")
        return

    print("\n=== SPENDING & INCOME CATEGORIES ===")
    for row in rows:
        tag = " [Transfer]" if row["is_transfer"] else ""
        print(f"  {row['name']}{tag} ({row['tx_count']} txns)")
    print()

def preview_matching_transactions(
    conn: sqlite3.Connection, keyword: str
) -> list[sqlite3.Row]:
    """Return transactions whose description contains keyword (case-insensitive).

    Args:
        conn: Active SQLite database connection.
        keyword: Substring to search for in transaction descriptions.

    Returns:
        List of matching sqlite3.Row records with current category names.
    """
    return conn.execute(
        """
        SELECT
            t.id,
            t.transaction_date,
            t.description,
            t.amount AS "amount [DECIMAL]",
            COALESCE(c.name, 'Uncategorized') AS current_category
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.id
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
        print(f"[OK] Saved auto-categorization rule for future imports.")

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
    args = parser.parse_args()

    init_db(args.db)
    with closing(get_connection(args.db)) as conn:
        if args.keyword and args.category:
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
