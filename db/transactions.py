"""CRUD repository functions for managing Transaction records in SQLite."""

import sqlite3
from dataclasses import replace

from db.mappers import row_to_transaction
from models import Transaction


def create_transaction(conn: sqlite3.Connection, tx: Transaction) -> Transaction:
    """Insert a new transaction record into the database.

    Args:
        conn: Active SQLite database connection.
        tx: Transaction instance to persist.

    Returns:
        A copy of the Transaction with its newly assigned database id.
    """
    cursor = conn.execute(
        """
        INSERT INTO transactions (
            account_id, transaction_date, description, amount,
            category_id, bill_id, transaction_hash
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            tx.account_id,
            tx.transaction_date,
            tx.description,
            tx.amount,
            tx.category_id,
            tx.bill_id,
            tx.transaction_hash,
        ),
    )
    return replace(tx, id=cursor.lastrowid)

def get_transaction_by_hash(
    conn: sqlite3.Connection, transaction_hash: str
) -> Transaction | None:
    """Retrieve a transaction matching the given SHA-256 deduplication hash.

    Args:
        conn: Active SQLite database connection.
        transaction_hash: Hexadecimal SHA-256 digest identifying the line item.

    Returns:
        The matching Transaction instance if already imported, otherwise None.
    """
    row = conn.execute(
        "SELECT * FROM transactions WHERE transaction_hash = ?",
        (transaction_hash,),
    ).fetchone()
    return row_to_transaction(row) if row else None

def list_transactions(
    conn: sqlite3.Connection,
    account_id: int | None = None,
    category_id: int | None = None,
) -> list[Transaction]:
    """Retrieve transactions optionally filtered by account_id or category_id.

    Args:
        conn: Active SQLite database connection.
        account_id: Optional account primary key filter.
        category_id: Optional category primary key filter.

    Returns:
        List of matching Transaction records sorted newest first.
    """
    clauses: list[str] = []
    params: list[int] = []
    if account_id is not None:
        clauses.append("account_id = ?")
        params.append(account_id)
    if category_id is not None:
        clauses.append("category_id = ?")
        params.append(category_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM transactions {where_sql} ORDER BY transaction_date DESC, id DESC",
        params,
    ).fetchall()
    return [row_to_transaction(row) for row in rows]
