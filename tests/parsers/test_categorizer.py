"""Unit and integration tests for transaction recategorization and keyword rules."""

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from categorizer import (
    preview_matching_transactions,
    recategorize_by_ids,
    recategorize_by_keyword,
    resolve_category_override,
)
from db.accounts import create_account
from db.billers import create_biller
from db.categories import get_or_create_category
from db.transactions import create_transaction, list_transactions
from models import Account, Biller, Transaction
from tx_importer import TxImportReport, import_csv_file


def _seed_transactions(conn: sqlite3.Connection) -> list[Transaction]:
    """Populate an in-memory database with sample categorized transactions."""
    bank = create_biller(conn, Biller(name="Golden 1 Credit Union"))
    assert bank.id is not None
    acct = create_account(conn, Account(number="*******971624", biller_id=bank.id))
    assert acct.id is not None

    software_cat = get_or_create_category(conn, "Shopping/Software")
    fuel_cat = get_or_create_category(conn, "Transportation/Fuel")

    txs = [
        create_transaction(
            conn,
            Transaction(
                account_id=acct.id,
                transaction_date=date(2025, 11, 27),
                description="Withdrawal at GOOGLE *FI BTP35",
                amount=Decimal("-54.17"),
                category_id=software_cat.id,
                transaction_hash="hash_google_1",
            ),
        ),
        create_transaction(
            conn,
            Transaction(
                account_id=acct.id,
                transaction_date=date(2025, 12, 27),
                description="Withdrawal at GOOGLE *FI BTP35",
                amount=Decimal("-54.17"),
                category_id=software_cat.id,
                transaction_hash="hash_google_2",
            ),
        ),
        create_transaction(
            conn,
            Transaction(
                account_id=acct.id,
                transaction_date=date(2025, 12, 28),
                description="Withdrawal at 7-ELEVEN #1234",
                amount=Decimal("-35.00"),
                category_id=fuel_cat.id,
                transaction_hash="hash_711_fuel",
            ),
        ),
        create_transaction(
            conn,
            Transaction(
                account_id=acct.id,
                transaction_date=date(2025, 12, 29),
                description="Withdrawal at 7-ELEVEN #1234",
                amount=Decimal("-8.50"),
                category_id=fuel_cat.id,
                transaction_hash="hash_711_snack",
            ),
        ),
    ]
    return txs


def test_preview_matching_transactions_case_insensitive(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify preview_matching_transactions matches substrings case-insensitively."""
    _seed_transactions(db_conn)

    matches = preview_matching_transactions(db_conn, "google *fi")
    assert len(matches) == 2
    assert matches[0]["current_category"] == "Shopping/Software"


def test_recategorize_by_keyword_updates_all_and_saves_rule(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify bulk keyword update modifies matching rows and persists an override rule."""
    _seed_transactions(db_conn)

    updated = recategorize_by_keyword(
        db_conn, "GOOGLE *FI", "Utilities/Phone", save_rule=True
    )
    assert updated == 2

    phone_cat = get_or_create_category(db_conn, "Utilities/Phone")
    phone_txs = list_transactions(db_conn, category_id=phone_cat.id)
    assert len(phone_txs) == 2

    # Saved rule should resolve future matching descriptions automatically
    resolved_id = resolve_category_override(
        db_conn, "Withdrawal at GOOGLE *FI XYZ99 Mountain View"
    )
    assert resolved_id == phone_cat.id


def test_recategorize_by_keyword_without_saving_rule(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify save_rule=False updates existing records without creating a rule."""
    _seed_transactions(db_conn)

    updated = recategorize_by_keyword(
        db_conn, "GOOGLE *FI", "Utilities/Phone", save_rule=False
    )
    assert updated == 2
    assert resolve_category_override(db_conn, "GOOGLE *FI") is None


def test_recategorize_by_keyword_rejects_blank_keyword(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify blank or whitespace-only keywords raise ValueError."""
    with pytest.raises(ValueError, match="Keyword cannot be empty"):
        recategorize_by_keyword(db_conn, "   ", "Utilities/Phone")


def test_recategorize_by_ids_updates_subset_only(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify recategorize_by_ids updates only selected rows and creates no rule."""
    txs = _seed_transactions(db_conn)
    snack_tx = txs[3]  # $8.50 7-ELEVEN purchase
    assert snack_tx.id is not None

    updated = recategorize_by_ids(db_conn, [snack_tx.id], "Food & Drink/Dining Out")
    assert updated == 1

    dining_cat = get_or_create_category(db_conn, "Food & Drink/Dining Out")
    fuel_cat = get_or_create_category(db_conn, "Transportation/Fuel")

    assert len(list_transactions(db_conn, category_id=dining_cat.id)) == 1
    assert len(list_transactions(db_conn, category_id=fuel_cat.id)) == 1
    assert resolve_category_override(db_conn, "7-ELEVEN") is None


def test_longest_keyword_rule_wins_precedence(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify more specific (longer) keyword rules take precedence over shorter ones."""
    recategorize_by_keyword(db_conn, "GOOGLE", "Shopping/Software", save_rule=True)
    recategorize_by_keyword(db_conn, "GOOGLE *FI", "Utilities/Phone", save_rule=True)

    phone_cat = get_or_create_category(db_conn, "Utilities/Phone")
    software_cat = get_or_create_category(db_conn, "Shopping/Software")

    assert resolve_category_override(db_conn, "GOOGLE *FI BTP35") == phone_cat.id
    assert resolve_category_override(db_conn, "GOOGLE *CLOUD") == software_cat.id


def test_saved_rule_overrides_csv_category_on_future_import(
    tmp_path: Path, db_conn: sqlite3.Connection
) -> None:
    """Verify a saved keyword rule overrides the bank's CSV category during import."""
    recategorize_by_keyword(db_conn, "GOOGLE *FI", "Utilities/Phone", save_rule=True)

    csv_content = """\
"Transaction List","Jan 01, 2026 to Jan 31, 2026"
"FREE CHECKING","*******971624"
"Date","Account","Account Type","Description","Check #","Category","Credit","Debit"
"01/27/2026","FREE CHECKING","Checking","Withdrawal at GOOGLE *FI BTP35","","Shopping/Software","","-54.17"
"""
    csv_file = tmp_path / "jan_2026.csv"
    csv_file.write_text(csv_content, encoding="utf-8")

    report = TxImportReport()
    import_csv_file(db_conn, csv_file, report)

    assert report.imported == 1
    phone_cat = get_or_create_category(db_conn, "Utilities/Phone")
    imported_txs = list_transactions(db_conn)
    assert len(imported_txs) == 1
    assert imported_txs[0].category_id == phone_cat.id


def test_hierarchical_category_preserves_slash_in_subcategory(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify 'Home/Mortgage/Rent' splits into parent 'Home' and child 'Mortgage/Rent'."""
    leaf = get_or_create_category(db_conn, "Home/Mortgage/Rent")
    assert leaf.name == "Mortgage/Rent"
    assert leaf.parent_id is not None

    parent = get_or_create_category(db_conn, "Home")
    assert leaf.parent_id == parent.id
    assert parent.parent_id is None