"""Defines the Category dataclass supporting two-level primary and sub-categories."""

from dataclasses import dataclass


@dataclass(kw_only=True)
class Category:
    """Represents a primary category (parent_id=None) or sub-category."""

    id: int | None = None
    name: str
    parent_id: int | None = None
    is_transfer: bool = False

