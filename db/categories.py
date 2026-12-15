"""CRUD repository and hierarchy helpers for managing Category records in SQLite."""

import sqlite3
from dataclasses import replace

from db.mappers import row_to_category
from models import Category

# Maps flat single-level CSV categories (e.g., from Citi Costco) to Primary/Sub paths
CATEGORY_ALIASES: dict[str, str] = {
    "auto rental": "Transportation/Auto Rental",
    "merchandise": "Shopping/General Merchandise",
    "organizations": "Charity/Organizations",
    "payments": "Transfer/Credit Card Payment",
    "restaurants": "Food & Drink/Dining Out",
    "services": "Home/Home Services",
    "vehicle services": "Transportation/Fuel",
}

def parse_category_path(raw_name: str) -> tuple[str, str | None]:
    """Normalize aliases and split a 'Primary/Subcategory' string on the first slash.

    Preserves slashes inside sub-category names (e.g., 'Home/Mortgage/Rent'
    becomes ('Home', 'Mortgage/Rent')).

    Args:
        raw_name: Raw category string from a CSV or user prompt.

    Returns:
        A tuple of (primary_name, sub_name_or_none).
    """
    cleaned = raw_name.strip()
    aliased = CATEGORY_ALIASES.get(cleaned.lower(), cleaned)
    parts = [part.strip() for part in aliased.split("/", maxsplit=1)]
    if len(parts) == 2 and parts[1]:
        return parts[0], parts[1]
    return parts[0], None

def create_category(conn: sqlite3.Connection, category: Category) -> Category:
    """Insert a new primary or sub-category record into the database.

    Args:
        conn: Active SQLite database connection.
        category: Category instance to persist.

    Returns:
        A copy of the Category with its newly assigned database id.
    """
    cursor = conn.execute(
        "INSERT INTO categories (name, parent_id, is_transfer) VALUES (?, ?, ?)",
        (category.name, category.parent_id, int(category.is_transfer)),
    )
    return replace(category, id=cursor.lastrowid)

def _get_category_by_parent_and_name(
    conn: sqlite3.Connection, parent_id: int | None, name: str
) -> Category | None:
    """Look up a category by exact parent_id and case-insensitive name."""
    if parent_id is None:
        row = conn.execute(
            "SELECT * FROM categories WHERE parent_id IS NULL AND LOWER(name) = LOWER(?)",
            (name,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM categories WHERE parent_id = ? AND LOWER(name) = LOWER(?)",
            (parent_id, name),
        ).fetchone()
    return row_to_category(row) if row else None

def get_category_by_name(conn: sqlite3.Connection, raw_name: str) -> Category | None:
    """Retrieve a category by 'Primary' or 'Primary/Subcategory' path string.

    Args:
        conn: Active SQLite database connection.
        raw_name: Category name or 'Primary/Subcategory' path.

    Returns:
        The matching Category instance if found, otherwise None.
    """
    primary_name, sub_name = parse_category_path(raw_name)
    primary = _get_category_by_parent_and_name(conn, None, primary_name)
    if primary is None or sub_name is None:
        return primary
    return _get_category_by_parent_and_name(conn, primary.id, sub_name)

def get_or_create_category(conn: sqlite3.Connection, raw_name: str) -> Category:
    """Fetch or create a two-level 'Primary' or 'Primary/Subcategory' hierarchy.

    Args:
        conn: Active SQLite database connection.
        raw_name: Category string (e.g., 'Home/Mortgage/Rent' or 'Utilities/Phone').

    Returns:
        The leaf Category instance (sub-category if '/' present, otherwise primary).
    """
    primary_name, sub_name = parse_category_path(raw_name)
    lowered_full = raw_name.lower()
    is_transfer = "transfer" in lowered_full or "credit card payment" in lowered_full

    primary = _get_category_by_parent_and_name(conn, None, primary_name)
    if primary is None:
        primary = create_category(
            conn,
            Category(
                name=primary_name,
                parent_id=None,
                is_transfer=is_transfer and sub_name is None,
            ),
        )

    if sub_name is None:
        return primary

    assert primary.id is not None
    sub = _get_category_by_parent_and_name(conn, primary.id, sub_name)
    if sub is None:
        sub = create_category(
            conn,
            Category(
                name=sub_name,
                parent_id=primary.id,
                is_transfer=is_transfer,
            ),
        )
    return sub

def list_categories(conn: sqlite3.Connection) -> list[Category]:
    """Retrieve all categories ordered by primary parent first, then sub-category name.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of all Category records.
    """
    rows = conn.execute(
        """
        SELECT c.*
        FROM categories c
        LEFT JOIN categories p ON c.parent_id = p.id
        ORDER BY COALESCE(p.name, c.name), c.parent_id IS NOT NULL, c.name
        """
    ).fetchall()
    return [row_to_category(row) for row in rows]


def delete_category(conn: sqlite3.Connection, raw_name: str) -> bool:
    """Delete an unused category by 'Primary' or 'Primary/Subcategory' path.

    Refuses deletion if any transactions still reference the category or if it
    is a parent category with existing sub-categories.

    Args:
        conn: Active SQLite database connection.
        raw_name: Category name or 'Primary/Subcategory' path to remove.

    Returns:
        True if the category was deleted, False if not found.

    Raises:
        ValueError: If transactions or sub-categories still reference this category.
    """
    target = get_category_by_name(conn, raw_name)
    if target is None or target.id is None:
        return False

    tx_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM transactions WHERE category_id = ?",
        (target.id,),
    ).fetchone()["cnt"]
    if tx_count > 0:
        raise ValueError(
            f"Cannot delete '{raw_name}': {tx_count} transaction(s) still use it."
        )

    child_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM categories WHERE parent_id = ?",
        (target.id,),
    ).fetchone()["cnt"]
    if child_count > 0:
        raise ValueError(
            f"Cannot delete '{raw_name}': {child_count} sub-category(ies) still exist under it."
        )

    with conn:
        conn.execute("DELETE FROM category_rules WHERE category_id = ?", (target.id,))
        cursor = conn.execute("DELETE FROM categories WHERE id = ?", (target.id,))
    return cursor.rowcount > 0
