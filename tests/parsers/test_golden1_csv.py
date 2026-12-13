"""Unit and integration tests for the Golden 1 Credit Union CSV parser and importer."""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sqlite3

from db.accounts import create_account
from db.billers import create_biller
from db.bills import create_bill
from db.transactions import list_transactions
from models import Account, Bill, Biller
from parsers.golden1_csv import can_parse_csv, parse_golden1_csv
from tx_importer import TxImportReport, import_csv_file

SAMPLE_GOLDEN1_CSV = """\
"Transaction List","Jan 01, 2025 to Dec 31, 2025"
"FREE CHECKING","*******999999"
"Date","Account","Account Type","Description","Check #","Category","Credit","Debit"
"12/31/2025","FREE CHECKING","Checking","Checking Deposit-ACH-A-1515151 PIZ PIZZA LLC (PAYROLL)","","Income/Payroll","2031.65",""
"12/31/2025","FREE CHECKING","Checking","Withdrawal-ACH-A-1111111 WEBPGANDE (WEB ONLINE)","","Utilities/Gas and Electric","","-369.63"
"12/30/2025","FREE CHECKING","Checking","Withdrawal at BURGER SHOP #29292","","Food & Drink/Dining Out","","-7.75"
"12/30/2025","FREE CHECKING","Checking","Withdrawal at BURGER SHOP #29292","","Food & Drink/Dining Out","","-7.75"
"""

def test_can_parse_golden1_csv(tmp_path: Path) -> None:
    """Verify can_parse_csv identifies Golden 1 headers and rejects unrelated CSVs."""
    valid_csv = tmp_path / "golden1.csv"
    valid_csv.write_text(SAMPLE_GOLDEN1_CSV, encoding="utf-8")

    invalid_csv = tmp_path / "other.csv"
    invalid_csv.write_text("Posted Date,Payee,Amount\n2025-12-31,Coffee,-5.00\n", encoding="utf-8")

    assert can_parse_csv(valid_csv) is True
    assert can_parse_csv(invalid_csv) is False

def test_parse_golden1_csv_extracts_rows_and_same_day_duplicates(tmp_path: Path) -> None:
    """Verify credits, debits, categories, and same-day identical purchases parse cleanly."""
    csv_file = tmp_path / "checking.csv"
    csv_file.write_text(SAMPLE_GOLDEN1_CSV, encoding="utf-8")

    rows = parse_golden1_csv(csv_file)

    assert len(rows) == 4
    assert rows[0].account_number == "*******999999"
    assert rows[0].account_label == "FREE CHECKING"
    assert rows[0].transaction_date == date(2025, 12, 31)
    assert rows[0].amount == Decimal("2031.65")
    assert rows[0].category_name == "Income/Payroll"

    assert rows[1].amount == Decimal("-369.63")
    assert rows[1].category_name == "Utilities/Gas and Electric"

    # Two identical $7.75 purchases on 12/30/2025 must receive distinct hashes
    assert rows[2].amount == Decimal("-7.75")
    assert rows[3].amount == Decimal("-7.75")
    assert rows[2].transaction_hash != rows[3].transaction_hash

def test_import_golden1_csv_deduplicates_and_links_bills(
    tmp_path: Path, db_conn: sqlite3.Connection
) -> None:
    """Verify CSV import auto-links matching utility bills and skips re-imported rows."""
    pge = create_biller(db_conn, Biller(name="PG&E"))
    pge_acct = create_account(db_conn, Account(number="5555555555-9", biller_id=pge.id))
    matching_bill = create_bill(
        db_conn,
        Bill(
            account_id=pge_acct.id,
            amount_due=Decimal("369.63"),
            due_date=date(2026, 1, 8),
            start_date=date(2025, 11, 7),
            end_date=date(2025, 12, 9),
        ),
    )

    csv_file = tmp_path / "checking.csv"
    csv_file.write_text(SAMPLE_GOLDEN1_CSV, encoding="utf-8")

    first_report = TxImportReport()
    import_csv_file(db_conn, csv_file, first_report)

    assert first_report.imported == 4
    assert first_report.linked_to_bills == 1
    assert first_report.skipped == 0
    assert first_report.errors == []

    saved_txs = list_transactions(db_conn)
    linked = [tx for tx in saved_txs if tx.bill_id == matching_bill.id]
    assert len(linked) == 1
    assert linked[0].amount == Decimal("-369.63")

    # Re-importing the exact same CSV should skip all 4 rows as duplicates
    second_report = TxImportReport()
    import_csv_file(db_conn, csv_file, second_report)

    assert second_report.imported == 0
    assert second_report.skipped == 4
