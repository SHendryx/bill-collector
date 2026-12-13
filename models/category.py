"""Defines the Category dataclass for classifying bank and credit card transactions."""

from dataclasses import dataclass


@dataclass(kw_only=True)
class Category:
    """Represents a spending or income category (e.g., 'Utilities/Gas and Electric')."""

    id: int | None = None
    name: str
    is_transfer: bool = False
