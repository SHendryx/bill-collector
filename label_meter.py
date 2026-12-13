"""CLI utility to list meters in SQLite and assign or update human-readable labels."""

import argparse
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from db import DEFAULT_DB_PATH, get_connection
from db.meters import delete_meter, list_meters, update_meter


def list_all_meters(conn: sqlite3.Connection) -> None:
    """Print an aligned table of all meters with biller, label, and active date range.

    Args:
        conn: Active SQLite database connection.
    """
    rows = conn.execute(
        """
        SELECT
            bl.name AS biller_name,
            m.number AS meter_number,
            COALESCE(m.label, '(unlabeled)') AS label,
            m.unit_of_measure AS unit,
            COUNT(mr.id) AS reading_count,
            MIN(b.start_date) AS first_date,
            MAX(b.end_date) AS last_date
        FROM meters m
        JOIN accounts a ON m.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        LEFT JOIN meter_readings mr ON mr.meter_id = m.id
        LEFT JOIN bills b ON mr.bill_id = b.id
        GROUP BY m.id
        ORDER BY bl.name, MIN(b.start_date), m.number
        """
    ).fetchall()

    if not rows:
        print("No meters found in database.")
        return

    headers = ["Biller", "Meter #", "Unit", "Label", "Bills", "Active Period"]
    table_rows: list[list[str]] = []

    for row in rows:
        period = (
            f"{row['first_date']} -> {row['last_date']}"
            if row["first_date"] and row["last_date"]
            else "No readings yet"
        )
        table_rows.append(
            [
                row["biller_name"],
                row["meter_number"],
                row["unit"],
                row["label"],
                str(row["reading_count"]),
                period,
            ]
        )

    widths = [len(h) for h in headers]
    for tr in table_rows:
        for i, cell in enumerate(tr):
            widths[i] = max(widths[i], len(cell))

    def fmt(cells: list[str]) -> str:
        # Right-align 'Bills' (index 4), left-align everything else
        parts = [
            cell.rjust(widths[i]) if i == 4 else cell.ljust(widths[i])
            for i, cell in enumerate(cells)
        ]
        return "  " + " | ".join(parts)

    print("\n=== REGISTERED METERS & ACTIVE PERIODS ===")
    print(fmt(headers))
    print("  " + "-+-".join("-" * w for w in widths))
    for tr in table_rows:
        print(fmt(tr))
    print()


def set_meter_label(conn: sqlite3.Connection, meter_number: str, label: str) -> bool:
    """Assign a human-readable label to the meter matching meter_number.

    Args:
        conn: Active SQLite database connection.
        meter_number: Unique serial or identifier number of the target meter.
        label: Descriptive label to assign (e.g., 'Grid Consumption').

    Returns:
        True if the meter was found and updated, False otherwise.
    """
    for meter in list_meters(conn):
        if meter.number == meter_number:
            updated = replace(meter, label=label)
            with conn:
                update_meter(conn, updated)
            print(f"[OK] Updated meter '{meter_number}' label to '{label}'.")
            return True

    print(f"[ERR] No meter found with number '{meter_number}'.")
    return False

def merge_meters(
    conn: sqlite3.Connection, bad_number: str, target_number: str
) -> bool:
    """Reassign all readings from a mistyped meter to the real meter and delete the duplicate.

    Args:
        conn: Active SQLite database connection.
        bad_number: Mistyped meter number to remove (e.g., from an OCR misread).
        target_number: Correct meter number that should receive all readings.

    Returns:
        True if the merge succeeded, False if either meter was not found or units mismatch.
    """
    if bad_number == target_number:
        print("[ERR] Source and target meter numbers cannot be identical.")
        return False

    meters_by_num = {m.number: m for m in list_meters(conn)}
    bad_meter = meters_by_num.get(bad_number)
    target_meter = meters_by_num.get(target_number)

    if bad_meter is None or bad_meter.id is None:
        print(f"[ERR] Source meter '{bad_number}' not found.")
        return False
    if target_meter is None or target_meter.id is None:
        print(f"[ERR] Target meter '{target_number}' not found.")
        return False
    if bad_meter.unit_of_measure != target_meter.unit_of_measure:
        print(
            f"[ERR] Unit mismatch: '{bad_number}' is {bad_meter.unit_of_measure.value}, "
            f"but '{target_number}' is {target_meter.unit_of_measure.value}."
        )
        return False

    with conn:
        cursor = conn.execute(
            "UPDATE meter_readings SET meter_id = ? WHERE meter_id = ?",
            (target_meter.id, bad_meter.id),
        )
        moved_count = cursor.rowcount
        delete_meter(conn, bad_meter.id)

    print(
        f"[OK] Merged '{bad_number}' into '{target_number}' "
        f"({moved_count} reading(s) reassigned and duplicate meter deleted)."
    )
    return True


def main() -> None:
    """Parse CLI arguments to list meters or set a label on a specific meter."""
    parser = argparse.ArgumentParser(
        description="List utility meters or assign a human-readable label to a meter."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite database file (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all meters currently in the database.",
    )
    parser.add_argument(
        "--number",
        type=str,
        default=None,
        help="Meter number to label (e.g., 4444444).",
    )
    parser.add_argument(
        "--label",
        type=str,
        default=None,
        help="Human-readable label to assign (e.g., 'Grid Consumption').",
    )
    parser.add_argument(
        "--merge-from",
        type=str,
        default=None,
        help="Duplicate/mistyped meter number to merge and delete.",
    )
    parser.add_argument(
        "--merge-into",
        type=str,
        default=None,
        help="Correct meter number that will inherit the readings.",
    )
    args = parser.parse_args()

    with closing(get_connection(args.db)) as conn:
        if args.merge_from and args.merge_into:
            merge_meters(conn, args.merge_from, args.merge_into)
        elif args.merge_from or args.merge_into:
            parser.error("Both --merge-from and --merge-into must be provided together.")
        elif args.number and args.label:
            set_meter_label(conn, args.number, args.label)
        elif args.number or args.label:
            parser.error("Both --number and --label must be provided together.")
        else:
            list_all_meters(conn)


if __name__ == "__main__":
    main()
