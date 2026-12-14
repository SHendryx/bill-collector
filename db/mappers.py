"""Helpers that convert SQLite rows into domain model objects."""

import sqlite3

from models import (
    Account,
    Bill,
    Biller,
    Category,
    Meter,
    MeterReading,
    Transaction,
    UnitOfMeasure,
)


def row_to_biller(row: sqlite3.Row) -> Biller:
    """Create a Biller object from a database row."""
    return Biller(
        id=row["id"],
        name=row["name"],
        website=row["website"],
    )


def row_to_account(row: sqlite3.Row) -> Account:
    """Create an Account object from a database row."""
    return Account(
        id=row["id"],
        number=row["number"],
        biller_id=row["biller_id"],
    )


def row_to_meter(row: sqlite3.Row) -> Meter:
    """Convert a SQLite row from the meters table into a Meter dataclass.

    Args:
        row: A sqlite3.Row retrieved from the meters table.

    Returns:
        A populated Meter instance.
    """
    return Meter(
        id=row["id"],
        number=row["number"],
        label=row["label"],
        account_id=row["account_id"],
        unit_of_measure=UnitOfMeasure(row["unit_of_measure"]),
    )


def row_to_bill(row: sqlite3.Row) -> Bill:
    """Convert a SQLite row from the bills table into a Bill dataclass.

    Args:
        row: A sqlite3.Row retrieved from the bills table.

    Returns:
        A populated Bill instance.
    """
    return Bill(
        id=row["id"],
        account_id=row["account_id"],
        amount_due=row["amount_due"],
        due_date=row["due_date"],
        start_date=row["start_date"],
        end_date=row["end_date"],
        file_hash=row["file_hash"],
    )


def row_to_meter_reading(row: sqlite3.Row) -> MeterReading:
    """Create a MeterReading object from a database row."""
    return MeterReading(
        id=row["id"],
        meter_id=row["meter_id"],
        bill_id=row["bill_id"],
        usage=row["usage"],
    )


def row_to_category(row: sqlite3.Row) -> Category:
    """Convert a SQLite row from the categories table into a Category dataclass.

    Args:
        row: A sqlite3.Row retrieved from the categories table.

    Returns:
        A populated Category instance.
    """
    return Category(
        id=row["id"],
        name=row["name"],
        parent_id=row["parent_id"],
        is_transfer=bool(row["is_transfer"]),
    )


def row_to_transaction(row: sqlite3.Row) -> Transaction:
    """Convert a SQLite row from the transactions table into a Transaction dataclass.

    Args:
        row: A sqlite3.Row retrieved from the transactions table.

    Returns:
        A populated Transaction instance.
    """
    return Transaction(
        id=row["id"],
        account_id=row["account_id"],
        transaction_date=row["transaction_date"],
        description=row["description"],
        amount=row["amount"],
        category_id=row["category_id"],
        bill_id=row["bill_id"],
        transaction_hash=row["transaction_hash"],
    )
