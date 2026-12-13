"""Unit and integration tests for the credit card CSV parser and importer."""

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

from db.categories import get_category_by_name
from db.transactions import list_transactions
from parsers.citi_costco_csv import can_parse_csv, parse_csv
from tx_importer import TxImportReport, import_csv_file

SAMPLE_CC_CSV = """\
"Time period of report:","Jan. 01, 2025 (09:00 AM) to Dec. 31, 2025 (09:00 AM)"

Date,Description,Debit,Credit,Category
"Jul 01, 2025","BUDGET RENT A CAR HONOLULU HI","337.7","","Auto Rental"
"Dec 16, 2025","AMAZON MKTPL*N66E85QM3 Amzn.com/billWA","10.23","","Merchandise"
"Dec 20, 2025","ONLINE PAYMENT THANK YOU","","500.00","Payments"
"""

def test_can_parse_credit_card_csv(tmp_path: Path) -> None:
    """Verify can_parse_csv identifies credit card headers and rejects others."""
    valid_csv = tmp_path / "cc.csv"
    valid_csv.write_text(SAMPLE_CC_CSV, encoding="utf-8")

    other_csv = tmp_path / "other.csv"
    other_csv.write_text("Date,Account,Account Type,Description\n", encoding="utf-8")

    assert can_parse_csv(valid_csv) is True
    assert can_parse_csv(other_csv) is False

def test_parse_credit_card_csv_normalizes_signs_and_payments(tmp_path: Path) -> None:
    """Verify Debit charges become negative, Credit payments positive, and transfers tagged."""
    csv_file = tmp_path / "visa_2025.csv"
    csv_file.write_text(SAMPLE_CC_CSV, encoding="utf-8")

    rows = parse_csv(csv_file)

    assert len(rows) == 3
    assert rows[0].transaction_date == date(2025, 7, 1)
    assert rows[0].amount == Decimal("-337.70")
    assert rows[0].category_name == "Auto Rental"

    assert rows[1].amount == Decimal("-10.23")
    assert rows[1].category_name == "Merchandise"

    assert rows[2].amount == Decimal("500.00")
    assert rows[2].category_name == "Transfer/Credit Card Payment"

def test_import_credit_card_csv_marks_payment_as_transfer(
    tmp_path: Path, db_conn: sqlite3.Connection
) -> None:
    """Verify imported card payments create a transfer category so spending isn't skewed."""
    csv_file = tmp_path / "visa_2025.csv"
    csv_file.write_text(SAMPLE_CC_CSV, encoding="utf-8")

    report = TxImportReport()
    import_csv_file(db_conn, csv_file, report)

    assert report.imported == 3
    assert report.errors == []

    saved = list_transactions(db_conn)
    assert len(saved) == 3

    transfer_cat = get_category_by_name(db_conn, "Transfer/Credit Card Payment")
    assert transfer_cat is not None
    assert transfer_cat.is_transfer is True
