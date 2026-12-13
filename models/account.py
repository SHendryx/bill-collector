"""Defines the Account model for bill collection."""

from dataclasses import dataclass


@dataclass(kw_only=True)
class Account:
    """Represent a bill collection account."""
    id: int | None = None
    number: str
    biller_id: int
