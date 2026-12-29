"""CSV transaction import pipeline, category manager, and automatic bill linker."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from categorizer import resolve_category_override
from db import get_connection, init_db
from db.categories import get_or_create_category
from db.transactions import create_transaction, get_transaction_by_hash
from importer import get_or_create_account, get_or_create_biller
from models import Transaction
from parsers import citi_costco_csv, golden1_csv
from parsers.csv_base import CsvParser, ParsedTransaction

# Maps lowercase substrings found in bank ACH descriptions to billers.name in SQLite
BILLER_KEYWORDS: dict[str, str] = {
    "smud": "SMUD",
    "pgande": "PG&E",
    "pg&e": "PG&E",
    "pacific gas": "PG&E",
    "chwd": "CHWD",
    "telcitrus heights": "CHWD",
    "citrus heights utility": "CHWD",
    "citrus heights water": "CHWD",
    "xpress bill pay": "CHWD",
    "guild": "Guild Mortgage",
    "xfinity": "Xfinity",
    "comcast": "Xfinity",
}

AVAILABLE_CSV_PARSERS: list[CsvParser] = [
    golden1_csv,
    citi_costco_csv,
]

@dataclass
class TxImportReport:
    """Summarizes imported, skipped, linked, and failed CSV transaction rows."""

    imported: int = 0
    skipped: int = 0
    linked_to_bills: int = 0
    errors: list[str] = field(default_factory=list)

    def format_summary(self) -> str:
        """Return a formatted multi-line summary of the CSV import run."""
        lines = [
            "",
            "=" * 60,
            "TRANSACTION CSV IMPORT REPORT",
            "=" * 60,
            f"Imported        : {self.imported}",
            f"Linked to Bills : {self.linked_to_bills}",
            f"Skipped (dups)  : {self.skipped}",
            f"Errors          : {len(self.errors)}",
        ]
        if self.errors:
            lines.append("\nErrors:")
            for err in self.errors:
                lines.append(f"  * {err}")
        lines.append("=" * 60)
        return "\n".join(lines)


def _detect_biller_name(description: str) -> str | None:
    """Match a bank transaction description against known utility/mortgage keywords.

    Args:
        description: Raw merchant/ACH description string from the bank CSV.

    Returns:
        Matching biller name in SQLite, or None if no keyword matches.
    """
    lowered = description.lower()
    for keyword, biller_name in BILLER_KEYWORDS.items():
        if keyword in lowered:
            return biller_name
    return None

def find_matching_bill_id(
    conn: sqlite3.Connection, tx: ParsedTransaction
) -> int | None:
    """Locate an unlinked Bill record matching an outgoing bank transaction.

    Matches by biller keyword, exact dollar amount, and proximity to due_date.

    Args:
        conn: Active SQLite database connection.
        tx: ParsedTransaction candidate to match against the bills table.

    Returns:
        Matching bills.id if found, otherwise None.
    """
    if tx.amount >= Decimal("0.00"):
        return None

    biller_name = _detect_biller_name(tx.description)
    if biller_name is None:
        return None

    target_amount = abs(tx.amount)
    window_start = tx.transaction_date - timedelta(days=20)
    window_end = tx.transaction_date + timedelta(days=30)

    row = conn.execute(
        """
        SELECT b.id
        FROM bills b
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        LEFT JOIN transactions t ON t.bill_id = b.id
        WHERE LOWER(bl.name) = LOWER(?)
          AND b.amount_due = ?
          AND b.due_date BETWEEN ? AND ?
          AND t.id IS NULL
        ORDER BY ABS(julianday(b.due_date) - julianday(?)) ASC
        LIMIT 1
        """,
        (
            biller_name,
            target_amount,
            window_start,
            window_end,
            tx.transaction_date,
        ),
    ).fetchone()

    return int(row["id"]) if row else None

def import_csv_file(
    conn: sqlite3.Connection, csv_path: Path, report: TxImportReport
) -> None:
    """Parse a single bank/card CSV file and persist new transactions into SQLite.

    Args:
        conn: Active SQLite database connection.
        csv_path: Path to the .csv file to import.
        report: TxImportReport accumulator updated in-place.
    """
    matched_parser = next(
        (p for p in AVAILABLE_CSV_PARSERS if p.can_parse_csv(csv_path)), None
    )
    if matched_parser is None:
        report.errors.append(f"{csv_path.name}: Unsupported CSV format.")
        return

    parsed_rows = matched_parser.parse_csv(csv_path)

    with conn:
        for tx in parsed_rows:
            if get_transaction_by_hash(conn, tx.transaction_hash) is not None:
                report.skipped += 1
                continue

            institution = get_or_create_biller(conn, tx.institution_name)
            assert institution.id is not None

            account = get_or_create_account(conn, tx.account_number, institution.id)
            assert account.id is not None

            category_id: int | None = resolve_category_override(conn, tx.description)
            if category_id is None and tx.category_name:
                cat = get_or_create_category(conn, tx.category_name)
                category_id = cat.id

            matched_bill_id = find_matching_bill_id(conn, tx)
            if matched_bill_id is not None:
                report.linked_to_bills += 1

            create_transaction(
                conn,
                Transaction(
                    account_id=account.id,
                    transaction_date=tx.transaction_date,
                    description=tx.description,
                    amount=tx.amount,
                    category_id=category_id,
                    bill_id=matched_bill_id,
                    transaction_hash=tx.transaction_hash,
                ),
            )
            report.imported += 1

def process_csv_paths(paths: list[Path], db_path: Path) -> TxImportReport:
    """Import one or more CSV files or directories of CSV files into SQLite.

    Args:
        paths: List of .csv file paths or directories containing .csv files.
        db_path: Path to the target SQLite database file.

    Returns:
        TxImportReport summarizing imported, linked, skipped, and failed rows.
    """
    init_db(db_path)
    report = TxImportReport()
    csv_files: list[Path] = []

    for path in paths:
        if path.is_file() and path.suffix.lower() == ".csv":
            csv_files.append(path)
        elif path.is_dir():
            csv_files.extend(
                sorted(
                    p
                    for p in path.rglob("*")
                    if p.is_file() and p.suffix.lower() == ".csv"
                )
            )
        else:
            report.errors.append(f"{path}: Not a valid CSV file or directory.")

    with closing(get_connection(db_path)) as conn:
        for csv_file in csv_files:
            try:
                import_csv_file(conn, csv_file, report)
            except (ValueError, OSError, sqlite3.Error) as exc:
                report.errors.append(f"{csv_file.name}: {exc}")

    print(report.format_summary())
    return report


def relink_unmatched_transactions(db_path: Path) -> int:
    """Scan unlinked transactions in SQLite and attach matching bill_id values.

    Args:
        db_path: Path to the SQLite database file.

    Returns:
        Number of previously unlinked transactions matched to a bill.
    """
    with closing(get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT
                t.id,
                t.transaction_date AS "transaction_date [DATE]",
                t.description,
                t.amount AS "amount [DECIMAL]",
                a.number
            FROM transactions t
            JOIN accounts a ON t.account_id = a.id
            WHERE t.bill_id IS NULL
            """
        ).fetchall()
        linked = 0
        with conn:
            for row in rows:
                tx = ParsedTransaction(
                    "",
                    row["number"],
                    "",
                    row["transaction_date"],
                    row["description"],
                    row["amount"],
                    None,
                    "",
                )
                bill_id = find_matching_bill_id(conn, tx)
                if bill_id is not None:
                    conn.execute(
                        "UPDATE transactions SET bill_id = ? WHERE id = ?",
                        (bill_id, row["id"]),
                    )
                    linked += 1
        return linked
