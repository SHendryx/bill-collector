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
from db.bills import create_bill
from db.categories import get_or_create_category
from db.meters import create_meter
from db.transactions import create_transaction
from models import (
    Account,
    Bill,
    Biller,
    Meter,
    Transaction,
    UnitOfMeasure,
)
from web.bills_queries import (
    list_biller_names,
    list_meters_summary,
    query_bills_with_readings,
    query_readings_by_bill_ids,
    update_bill_record,
    update_meter_label,
    update_meter_reading_value,
)
from web.bills_template import render_bills_page
from web.dashboard_template import render_dashboard_page
from web.server import _get_category_paths, _query_transactions
from web.tx_template import render_categorizer_page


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

def test_bills_page_queries_and_updates(db_conn: sqlite3.Connection) -> None:
    """Verify /bills queries exclude banks without bills and persist inline edits."""
    bank = create_biller(db_conn, Biller(name="Golden 1 Credit Union"))
    assert bank.id is not None
    create_account(db_conn, Account(number="*******971624", biller_id=bank.id))

    smud = create_biller(db_conn, Biller(name="SMUD"))
    assert smud.id is not None
    smud_acct = create_account(db_conn, Account(number="7022899", biller_id=smud.id))
    assert smud_acct.id is not None

    meter_grid = create_meter(
        db_conn,
        Meter(
            account_id=smud_acct.id,
            number="99001122",
            unit_of_measure=UnitOfMeasure.KWH,
            label="Grid Consumption",
        ),
    )
    meter_solar = create_meter(
        db_conn,
        Meter(
            account_id=smud_acct.id,
            number="11002233",
            unit_of_measure=UnitOfMeasure.KWH,
            label="Solar Generation",
        ),
    )
    assert meter_grid.id is not None and meter_solar.id is not None

    bill = create_bill(
        db_conn,
        Bill(
            account_id=smud_acct.id,
            start_date=date(2025, 6, 21),
            end_date=date(2025, 7, 22),
            due_date=date(2025, 8, 20),
            amount_due=Decimal("234.90"),
        ),
    )
    assert bill.id is not None

    with db_conn:
        r_solar_id = db_conn.execute(
            "INSERT INTO meter_readings (bill_id, meter_id, usage) VALUES (?, ?, ?)",
            (bill.id, meter_solar.id, 72200),
        ).lastrowid
        r_grid_id = db_conn.execute(
            "INSERT INTO meter_readings (bill_id, meter_id, usage) VALUES (?, ?, ?)",
            (bill.id, meter_grid.id, 107000),
        ).lastrowid
    assert r_solar_id is not None and r_grid_id is not None

    # Only billers with actual bills appear in the dropdown
    assert list_biller_names(db_conn) == ["SMUD"]

    # Readings sort alphabetically by label ('Grid Consumption' before 'Solar Generation')
    readings = query_readings_by_bill_ids(db_conn, [bill.id])[bill.id]
    assert [r["meter_label"] for r in readings] == [
        "Grid Consumption",
        "Solar Generation",
    ]

    # Test inline bill, reading, and meter label updates
    update_bill_record(
        db_conn,
        bill_id=bill.id,
        start_date_str="2025-06-21",
        end_date_str="2025-07-22",
        due_date_str="2025-08-21",
        amount_due_str="235.00",
    )
    update_meter_reading_value(db_conn, reading_id=r_grid_id, usage_str="1075.50")
    update_meter_label(db_conn, meter_id=meter_solar.id, label="Solar Export")

    updated_bills = query_bills_with_readings(db_conn, biller="SMUD", month="2025-07")
    assert len(updated_bills) == 1
    assert updated_bills[0]["amount_due"] == Decimal("235.00")

    updated_readings = query_readings_by_bill_ids(db_conn, [bill.id])[bill.id]
    assert updated_readings[0]["usage"] == Decimal("1075.50")
    assert updated_readings[1]["meter_label"] == "Solar Export"

def test_render_bills_page_drilldown_visibility(db_conn: sqlite3.Connection) -> None:
    """Verify /bills hides edit table until a drill-down filter is active."""
    smud = create_biller(db_conn, Biller(name="SMUD"))
    assert smud.id is not None
    acct = create_account(db_conn, Account(number="7022899", biller_id=smud.id))
    assert acct.id is not None
    bill = create_bill(
        db_conn,
        Bill(
            account_id=acct.id,
            start_date=date(2025, 6, 21),
            end_date=date(2025, 7, 22),
            due_date=date(2025, 8, 20),
            amount_due=Decimal("234.90"),
        ),
    )
    assert bill.id is not None

    meters = list_meters_summary(db_conn)
    landing_html = render_bills_page(
        bills=[],
        readings_by_bill={},
        meters=meters,
        biller_names=["SMUD"],
        chart_months=["2025-07"],
        chart_series={"SMUD": [234.90]},
    )
    assert "Click any point on the chart above" in landing_html
    assert "Editable Bill Statements" not in landing_html

    bills = query_bills_with_readings(db_conn, biller="SMUD")
    drilldown_html = render_bills_page(
        bills=bills,
        readings_by_bill={},
        meters=meters,
        biller_names=["SMUD"],
        chart_months=["2025-07"],
        chart_series={"SMUD": [234.90]},
        biller_filter="SMUD",
    )
    assert "Editable Bill Statements (1 matching)" in drilldown_html
    assert "234.90" in drilldown_html
