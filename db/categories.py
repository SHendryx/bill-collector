"""CRUD repository functions for managing Category records in SQLite."""

import sqlite3
from dataclasses import replace

from db.mappers import row_to_category
from models import Category


def create_category(conn: sqlite3.Connection, category: Category) -> Category:
    """Insert a new category record into the database.

    Args:
        conn: Active SQLite database connection.
        category: Category instance to persist.

    Returns:
        A copy of the Category with its newly assigned database id.
    """
    cursor = conn.execute(
        "INSERT INTO categories (name, is_transfer) VALUES (?, ?)",
        (category.name, int(category.is_transfer)),
    )
    return replace(category, id=cursor.lastrowid)

def get_category_by_name(conn: sqlite3.Connection, name: str) -> Category | None:
    """Retrieve a category by case-insensitive name.

    Args:
        conn: Active SQLite database connection.
        name: Category name string.

    Returns:
        The matching Category instance if found, otherwise None.
    """
    row = conn.execute(
        "SELECT * FROM categories WHERE LOWER(name) = LOWER(?)", (name,)
    ).fetchone()
    return row_to_category(row) if row else None

def list_categories(conn: sqlite3.Connection) -> list[Category]:
    """Retrieve all categories ordered alphabetically by name.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of all Category records.
    """
    rows = conn.execute("SELECT * FROM categories ORDER BY name").fetchall()
    return [row_to_category(row) for row in rows]
