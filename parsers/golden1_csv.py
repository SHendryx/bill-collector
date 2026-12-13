"""Parser implementation for Golden 1 Credit Union CSV transaction exports."""

import csv
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from parsers.csv_base import ParsedTransaction, compute_tx_hash


def can_parse_csv(csv_path: Path) -> bool:
    """Check whether a CSV file matches the Golden 1 Credit Union export format.

    Args:
        csv_path: Path to the candidate .csv file.

    Returns:
        True if the expected Golden 1 header row is present within the first 5 lines.
    """
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for _ in range(5):
            row = next(reader, None)
            if row and row[:4] == ["Date", "Account", "Account Type", "Description"]:
                return True
    return False

def parse_csv(
    csv_path: Path, institution_name: str = "Golden 1 Credit Union"
) -> list[ParsedTransaction]:
    """Parse a Golden 1 Credit Union CSV export into ParsedTransaction records.

    Args:
        csv_path: Path to the Golden 1 CSV file.
        institution_name: Biller/institution name stored in the billers table.

    Returns:
        List of ParsedTransaction objects ready for database import.

    Raises:
        ValueError: If the CSV does not contain the expected header structure.
    """
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        preamble_1 = next(reader, [])
        preamble_2 = next(reader, [])

        account_label = preamble_2[0].strip() if len(preamble_2) >= 1 else "Checking"
        account_number = preamble_2[1].strip() if len(preamble_2) >= 2 else account_label

        header: list[str] | None = None
        for candidate in (preamble_1, preamble_2):
            if candidate and candidate[:4] == ["Date", "Account", "Account Type", "Description"]:
                header = candidate
                break

        if header is None:
            for row in reader:
                if row and row[:4] == ["Date", "Account", "Account Type", "Description"]:
                    header = row
                    break

        if header is None:
            raise ValueError(f"Could not find Golden 1 CSV header in '{csv_path.name}'.")

        dict_reader = csv.DictReader(f, fieldnames=header)
        seen_counts: Counter[tuple[date, str, Decimal]] = Counter()
        results: list[ParsedTransaction] = []

        for raw_row in dict_reader:
            date_str = (raw_row.get("Date") or "").strip()
            if not date_str:
                continue

            tx_date = datetime.strptime(date_str, "%m/%d/%Y").date()
            description = (raw_row.get("Description") or "").strip()
            category_raw = (raw_row.get("Category") or "").strip() or None

            credit_str = (raw_row.get("Credit") or "").strip().replace(",", "")
            debit_str = (raw_row.get("Debit") or "").strip().replace(",", "")

            if credit_str:
                amount = Decimal(credit_str)
            elif debit_str:
                amount = Decimal(debit_str)
            else:
                continue

            key = (tx_date, description, amount)
            seen_counts[key] += 1
            tx_hash = compute_tx_hash(
                account_number, tx_date, description, amount, seen_counts[key]
            )

            results.append(
                ParsedTransaction(
                    institution_name=institution_name,
                    account_number=account_number,
                    account_label=account_label,
                    transaction_date=tx_date,
                    description=description,
                    amount=amount,
                    category_name=category_raw,
                    transaction_hash=tx_hash,
                )
            )

    return results

# Alias preserved for backward compatibility with existing tests
parse_golden1_csv = parse_csv
