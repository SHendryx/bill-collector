"""Defines intermediate data structures, protocol, and hashing helpers for CSV parsers."""

import hashlib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ParsedTransaction:
    """Holds extracted line-item transaction details before database persistence."""

    institution_name: str
    account_number: str
    account_label: str
    transaction_date: date
    description: str
    amount: Decimal
    category_name: str | None
    transaction_hash: str

class CsvParser(Protocol):
    """Protocol defining the required interface for all bank/card CSV parsers."""

    def can_parse_csv(self, csv_path: Path) -> bool:
        """Return True if this parser supports the given CSV file."""
        ...

    def parse_csv(self, csv_path: Path) -> list[ParsedTransaction]:
        """Extract structured ParsedTransaction records from the CSV file."""
        ...

def compute_tx_hash(
    account_number: str,
    tx_date: date,
    description: str,
    amount: Decimal,
    occurrence: int,
) -> str:
    """Generate a deterministic SHA-256 hash for a single transaction line item.

    Args:
        account_number: Account identifier string.
        tx_date: Date the transaction posted.
        description: Merchant or transaction description text.
        amount: Signed transaction amount (negative for expenses, positive for credits).
        occurrence: 1-based index for identical (date, description, amount) rows in a file.

    Returns:
        64-character lowercase SHA-256 hex digest string.
    """
    payload = f"{account_number}|{tx_date.isoformat()}|{description}|{amount:.2f}|{occurrence}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
