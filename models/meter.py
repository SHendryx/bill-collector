"""Defines the Meter and UnitOfMeasure models for utility meters."""

from dataclasses import dataclass
from enum import StrEnum


class UnitOfMeasure(StrEnum):
    """Supported units of measurement for utility meter readings."""

    KWH = "kWh"
    THERMS = "Therms"
    CCF = "CCF"


@dataclass(kw_only=True)
class Meter:
    """Represents a physical utility meter linked to an account."""

    id: int | None = None
    number: str
    label: str | None = None
    account_id: int
    unit_of_measure: UnitOfMeasure
