"""Unit tests for Web UI query filters, recategorization actions, and HTML rendering."""

import sqlite3
from datetime import date
from decimal import Decimal

from categorizer import (
    recategorize_by_ids,
    recategorize_by_keyword,
    resolve_category_override,
)
from db.accounts import create_account
from db.analytics import (
    get_annual_spending_by_biller,
    get_annual_usage_by_meter,
    get_monthly_cash_flow,
    get_spending_by_category,
)
from db.billers import create_biller
from db.categories import get_or_create_category
from db.transactions import create_transaction
from models import Account, Biller, Transaction
from web_dashboard_template import render_dashboard_page
from web_templates import render_categorizer_page
from web_ui import _get_category_paths, _query_transactions


def _seed_web_data(conn: sqlite3.Connection) -> list[int]:
    """Populate an in-memory database with hierarchical categories and transactions."""
    bank = create_biller(conn, Biller(name="Golden 1 Credit Union"))
    assert bank.id is not None
    acct = create_account(conn, Account(number="*******999999", biller_id=bank.id))
    assert acct.id is not None

    dining = get_or_create_category(conn, "Food & Drink/Dining Out")
    auto_ins = get_or_create_category(conn, "Auto/Insurance")
    plain_ins = get_or_create_category(conn, "Insurance")
    income = get_or_create_category(conn, "Income/Payroll")

    records = [
        Transaction(
            account_id=acct.id,
            transaction_date=date(2025, 9, 15),
            description="PIZZA HUT #11111",
            amount=Decimal("-18.50"),
            category_id=dining.id,
            transaction_hash="web_tx_1",
        ),
        Transaction(
            account_id=acct.id,
            transaction_date=date(2025, 9, 20),
            description="PEST CONTROL",
            amount=Decimal("-47.00"),
            category_id=auto_ins.id,
            transaction_hash="web_tx_2",
        ),
        Transaction(
            account_id=acct.id,
            transaction_date=date(2025, 10, 5),
            description="GENERAL CONSULTING FEE",
            amount=Decimal("-100.00"),
            category_id=plain_ins.id,
            transaction_hash="web_tx_3",
        ),
        Transaction(
            account_id=acct.id,
            transaction_date=date(2025, 9, 30),
            description="PAYROLL DEPOSIT",
            amount=Decimal("2000.00"),
            category_id=income.id,
            transaction_hash="web_tx_4",
        ),
    ]
    created_ids: list[int] = []
    for tx in records:
        saved = create_transaction(conn, tx)
        assert saved.id is not None
        created_ids.append(saved.id)
    return created_ids


def test_query_transactions_category_prefix_isolation(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify filtering by 'Insurance' excludes 'Auto/Insurance'."""
    _seed_web_data(db_conn)

    ins_rows = _query_transactions(db_conn, category="Insurance")
    assert len(ins_rows) == 1
    assert ins_rows[0]["description"] == "GENERAL CONSULTING FEE"

    food_rows = _query_transactions(db_conn, category="Food & Drink")
    assert len(food_rows) == 1
    assert food_rows[0]["description"] == "PIZZA HUT #11111"


def test_query_transactions_month_and_search_filters(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify YYYY-MM month and search substring filters work together."""
    _seed_web_data(db_conn)

    sept_rows = _query_transactions(db_conn, month="2025-09")
    assert len(sept_rows) == 3

    pizza_rows = _query_transactions(db_conn, search="pizza", month="2025-09")
    assert len(pizza_rows) == 1
    assert pizza_rows[0]["amount"] == Decimal("-18.50")


def test_web_recategorize_checked_rows_and_save_rule(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify checked-row recategorization and keyword rule persistence work together."""
    tx_ids = _seed_web_data(db_conn)
    pest_tx_id = tx_ids[1]

    updated = recategorize_by_ids(db_conn, [pest_tx_id], "Home/Pest Control")
    assert updated == 1

    recategorize_by_keyword(
        db_conn, "PEST", "Home/Pest Control", save_rule=True
    )
    pest_cat = get_or_create_category(db_conn, "Home/Pest Control")
    assert resolve_category_override(db_conn, "PY *Pest Contr") == pest_cat.id


def test_render_categorizer_and_dashboard_html(
    db_conn: sqlite3.Connection,
) -> None:
    """Verify both HTML templates render rows, URL-encoded links, and TOTAL footers."""
    _seed_web_data(db_conn)

    rows = _query_transactions(db_conn)
    categories = _get_category_paths(db_conn)
    cat_html = render_categorizer_page(rows, categories, banner="Test Banner")

    assert "Test Banner" in cat_html
    assert "Food &amp; Drink/Dining Out" in cat_html
    assert "PIZZA HUT #11111" in cat_html

    dash_html = render_dashboard_page(
        cashflow=get_monthly_cash_flow(db_conn),
        primary_cats=get_spending_by_category(db_conn, group_by_primary=True),
        sub_cats=get_spending_by_category(db_conn, group_by_primary=False),
        annual_bills=get_annual_spending_by_biller(db_conn),
        annual_usage=get_annual_usage_by_meter(db_conn),
        available_years=["2025"],
        selected_year="2025",
    )

    assert "TOTAL" in dash_html
    assert "$2,000.00" in dash_html
    assert "$165.50" in dash_html
    assert "/transactions?category=Food%20%26%20Drink/Dining%20Out" in dash_html
