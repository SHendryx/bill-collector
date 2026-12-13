"""Defines intermediate data structures, parser protocol, and regex helpers for PDF bills."""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from models import UnitOfMeasure


@dataclass
class ParsedReading:
    """Holds extracted meter usage details before saving to the database."""

    meter_number: str
    usage: Decimal
    unit_of_measure: UnitOfMeasure = UnitOfMeasure.KWH
    meter_label: str | None = None


@dataclass
class ParsedBill:
    """Holds extracted billing details and associated readings from a single PDF."""

    source_file: Path
    biller_name: str
    account_number: str
    amount_due: Decimal
    due_date: date
    start_date: date
    end_date: date
    file_hash: str = ""
    readings: list[ParsedReading] = field(default_factory=list)


class BillParser(Protocol):
    """Protocol defining the required interface for all utility bill parsers."""

    def can_parse(self, text: str) -> bool:
        """Return True if this parser supports the given extracted PDF text."""
        ...

    def parse(self, text: str, pdf_path: Path) -> ParsedBill:
        """Extract structured billing and usage data from raw PDF text."""
        ...


def extract_regex(pattern: str, text: str, field_name: str) -> str:
    """Extract the first capture group matching pattern from text.

    Args:
        pattern: Regular expression containing at least one capture group.
        text: Raw text extracted from a PDF document.
        field_name: Descriptive field name used in error messages if no match is found.

    Returns:
        The stripped string matched by the first capture group.

    Raises:
        ValueError: If the pattern does not match anywhere in the text.
    """
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    if not match:
        raise ValueError(f"Could not find '{field_name}' in PDF text.")
    return match.group(1).strip()
