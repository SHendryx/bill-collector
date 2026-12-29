"""Unit tests for unified argparse subcommands in main.py."""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

import importer
import main
from db import get_connection, init_db
from db.accounts import create_account
from db.billers import create_biller
from db.bills import create_bill
from db.categories import get_or_create_category
from db.meters import create_meter
from db.transactions import create_transaction
from models import Account, Bill, Biller, Meter, Transaction, UnitOfMeasure
from parsers.base import ParsedBill, ParsedReading


def _seed_cli_db(db_path: Path) -> None:
    """Initialize and populate a temporary SQLite database for CLI subcommand tests."""
    init_db(db_path)
    conn = get_connection(db_path)
    with conn:
        smud = create_biller(conn, Biller(name="SMUD"))
        assert smud.id is not None
        smud_acct = create_account(conn, Account(number="7777777", biller_id=smud.id))
        assert smud_acct.id is not None

        create_meter(
            conn,
            Meter(
                account_id=smud_acct.id,
                number="99999999",
                unit_of_measure=UnitOfMeasure.KWH,
            ),
        )
        create_bill(
            conn,
            Bill(
                account_id=smud_acct.id,
                start_date=date(2025, 6, 21),
                end_date=date(2025, 7, 22),
                due_date=date(2025, 8, 20),
                amount_due=Decimal("234.90"),
            ),
        )

        bank = create_biller(conn, Biller(name="Golden 1 Credit Union"))
        assert bank.id is not None
        bank_acct = create_account(
            conn, Account(number="*******999999", biller_id=bank.id)
        )
        assert bank_acct.id is not None

        uncat = get_or_create_category(conn, "Uncategorized")
        create_transaction(
            conn,
            Transaction(
                account_id=bank_acct.id,
                transaction_date=date(2025, 8, 10),
                description="ACH Withdrawal SMUD",
                amount=Decimal("-234.90"),
                category_id=uncat.id,
                transaction_hash="cli_test_smud_tx",
            ),
        )
    conn.close()


def test_cli_import_relink_subcommand(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify 'main.py import --relink' matches unlinked transactions to bills."""
    db_file = tmp_path / "cli_test.db"
    _seed_cli_db(db_file)

    monkeypatch.setattr(
        sys, "argv", ["bill-collector", "--db", str(db_file), "import", "--relink"]
    )
    main.main()

    out = capsys.readouterr().out
    assert "Linked 1 previously unlinked transaction(s)." in out


def test_cli_categorize_and_meters_subcommands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify 'categorize' and 'meters' subcommands update records via CLI flags."""
    db_file = tmp_path / "cli_test.db"
    _seed_cli_db(db_file)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "bill-collector",
            "--db",
            str(db_file),
            "categorize",
            "--keyword",
            "SMUD",
            "--category",
            "Utilities/Electric",
        ],
    )
    main.main()
    out_cat = capsys.readouterr().out
    assert "Updated 1 transaction(s) to 'Utilities/Electric'." in out_cat

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "bill-collector",
            "--db",
            str(db_file),
            "meters",
            "--meter",
            "99999999",
            "--label",
            "Grid Consumption",
        ],
    )
    main.main()
    out_meter = capsys.readouterr().out
    assert "Labeled meter '99999999' as 'Grid Consumption'." in out_meter


def test_cli_dashboard_and_web_subcommands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify 'dashboard --cashflow' renders and 'web' forwards host/port arguments."""
    db_file = tmp_path / "cli_test.db"
    _seed_cli_db(db_file)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "bill-collector",
            "--db",
            str(db_file),
            "dashboard",
            "--cashflow",
            "--year",
            "2025",
        ],
    )
    main.main()
    out_dash = capsys.readouterr().out
    assert "2025-08" in out_dash
    assert "$234.90" in out_dash

    captured_web_args: dict[str, object] = {}

    def _fake_serve(db_path: Path, host: str, port: int) -> None:
        captured_web_args["db"] = db_path
        captured_web_args["host"] = host
        captured_web_args["port"] = port

    monkeypatch.setattr(main, "serve_web_ui", _fake_serve)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "bill-collector",
            "--db",
            str(db_file),
            "web",
            "--host",
            "0.0.0.0",
            "--port",
            "9090",
        ],
    )
    main.main()
    assert captured_web_args == {"db": db_file, "host": "0.0.0.0", "port": 9090}


def test_cli_dump_text_missing_file_exits(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify 'dump-text' prints an error and exits with code 1 when PDF is missing."""
    monkeypatch.setattr(
        sys, "argv", ["bill-collector", "dump-text", "nonexistent_bill.pdf"]
    )
    with pytest.raises(SystemExit) as exc_info:
        main.main()

    assert exc_info.value.code == 1
    assert "File not found" in capsys.readouterr().out


def test_cli_import_single_pdf_and_csv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify 'main.py import' handles a single PDF file and positional CSV file."""
    db_file = tmp_path / "cli_import.db"

    # 1. Create a minimal 1-page PDF in tmp_path and stub parse_bill_pdf
    pdf_file = tmp_path / "smud_jan.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(pdf_file)
    doc.close()

    def _fake_parse_bill_pdf(path: Path) -> ParsedBill:
        return ParsedBill(
            biller_name="SMUD",
            account_number="99999999",
            start_date=date(2025, 12, 20),
            end_date=date(2026, 1, 22),
            due_date=date(2026, 2, 18),
            amount_due=Decimal("185.40"),
            readings=[
                ParsedReading(
                    meter_number="99999999",
                    usage=Decimal("640.00"),
                    unit_of_measure=UnitOfMeasure.KWH,
                )
            ],
            source_file=path,
            file_hash="",
        )


    monkeypatch.setattr(importer, "parse_bill_pdf", _fake_parse_bill_pdf)

    # 2. Create a synthetic Golden 1 CSV file in tmp_path
    csv_file = tmp_path / "golden1_jan.csv"
    csv_file.write_text(
        "Account Name,Account Number\n"
        "Checking,*******000000\n"
        "Date,Account,Account Type,Description,Category,Credit,Debit,Balance\n"
        "02/05/2026,*******000000,Checking,ACH Withdrawal SMUD,Utilities,,-185.40,1200.00\n",
        encoding="utf-8",
    )

    # 3. Pass both files directly to 'main.py import'
    monkeypatch.setattr(
        sys,
        "argv",
        ["bill-collector", "--db", str(db_file), "import", str(pdf_file), str(csv_file)],
    )
    main.main()

    out = capsys.readouterr().out
    assert "Summary: 1 imported, 0 skipped (duplicate), 0 failed." in out
    assert "Imported        : 1" in out
    assert "Linked to Bills : 1" in out
