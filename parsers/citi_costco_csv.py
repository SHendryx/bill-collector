"""Parser implementation for credit card CSV exports with Date,Description,Debit,Credit,Category."""

import csv
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from parsers.csv_base import ParsedTransaction, compute_tx_hash

EXPECTED_HEADER = ["Date", "Description", "Debit", "Credit", "Category"]
PAYMENT_KEYWORDS = ("payment thank you", "automatic payment", "online payment", "autopay")

def can_parse_csv(csv_path: Path) -> bool:
    """Check whether a CSV file matches the Citi Costco Visa export header format.

    Args:
        csv_path: Path to the candidate .csv file.

    Returns:
        True if the expected header row is present within the first 6 lines.
    """
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for _ in range(6):
            row = next(reader, None)
            if row and [col.strip() for col in row[:5]] == EXPECTED_HEADER:
                return True
    return False

def parse_csv(
    csv_path: Path,
    institution_name: str = "Citi Costco Visa",
    account_number: str | None = None,
) -> list[ParsedTransaction]:
    """Parse a Citi Costco Visa CSV export into normalized ParsedTransaction records.

    Converts positive Debit charges into negative Decimal amounts (expenses)
    and keeps Credit payments/refunds as positive Decimal amounts.

    Args:
        csv_path: Path to the Citi Costco Visa CSV file.
        institution_name: Card issuer name stored in the billers table.
        account_number: Optional account identifier; defaults to parent folder or filename.

    Returns:
        List of ParsedTransaction objects ready for database persistence.

    Raises:
        ValueError: If the CSV does not contain the expected header row.
    """
    resolved_account = account_number or csv_path.stem

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header: list[str] | None = None

        for row in reader:
            cleaned_row = [col.strip() for col in row]
            if cleaned_row[:5] == EXPECTED_HEADER:
                header = cleaned_row
                break

        if header is None:
            raise ValueError(f"Could not find Citi Costco Visa CSV header in '{csv_path.name}'.")

        dict_reader = csv.DictReader(f, fieldnames=header)
        seen_counts: Counter[tuple[date, str, Decimal]] = Counter()
        results: list[ParsedTransaction] = []

        for raw_row in dict_reader:
            date_str = (raw_row.get("Date") or "").strip()
            if not date_str:
                continue

            tx_date = datetime.strptime(date_str, "%b %d, %Y").date()
            description = (raw_row.get("Description") or "").strip()
            category_raw = (raw_row.get("Category") or "").strip() or None

            debit_str = (raw_row.get("Debit") or "").strip().replace(",", "")
            credit_str = (raw_row.get("Credit") or "").strip().replace(",", "")

            if debit_str:
                amount = -abs(Decimal(debit_str))
            elif credit_str:
                amount = abs(Decimal(credit_str))
                if any(kw in description.lower() for kw in PAYMENT_KEYWORDS):
                    category_raw = "Transfer/Credit Card Payment"
            else:
                continue

            key = (tx_date, description, amount)
            seen_counts[key] += 1
            tx_hash = compute_tx_hash(
                resolved_account, tx_date, description, amount, seen_counts[key]
            )

            results.append(
                ParsedTransaction(
                    institution_name=institution_name,
                    account_number=resolved_account,
                    account_label=institution_name,
                    transaction_date=tx_date,
                    description=description,
                    amount=amount,
                    category_name=category_raw,
                    transaction_hash=tx_hash,
                )
            )

    return results
