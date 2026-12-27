"""Database query and update helpers for the Bills & Meters Web UI page."""

import sqlite3
from datetime import date
from decimal import ROUND_DOWN, Decimal


def list_biller_names(conn: sqlite3.Connection) -> list[str]:
    """Return sorted list of distinct biller names that have at least one bill.

    Args:
        conn: Active SQLite database connection.

    Returns:
        Alphabetically sorted list of utility/mortgage biller names.
    """
    rows = conn.execute(
        """
        SELECT DISTINCT bl.name
        FROM billers bl
        JOIN accounts a ON a.biller_id = bl.id
        JOIN bills b ON b.account_id = a.id
        ORDER BY bl.name
        """
    ).fetchall()
    return [row["name"] for row in rows]


def query_bills_with_readings(
    conn: sqlite3.Connection,
    biller: str = "",
    year: str = "",
    month: str = "",
    limit: int = 100,
) -> list[sqlite3.Row]:

    """Query bills with account info, linked bank transaction status, and meter readings.

    Args:
        conn: Active SQLite database connection.
        biller: Optional exact biller name filter.
        year: Optional 4-digit year filter (matched against bill end_date).
        limit: Maximum number of bills to return.

    Returns:
        List of sqlite3.Row objects ordered newest bill end_date first.
    """
    sql = """
        SELECT
            b.id AS bill_id,
            bl.name AS biller_name,
            a.number AS account_number,
            b.start_date AS "start_date [DATE]",
            b.end_date AS "end_date [DATE]",
            b.due_date AS "due_date [DATE]",
            b.amount_due AS "amount_due [DECIMAL]",
            t.id AS linked_tx_id,
            t.transaction_date AS "paid_date [DATE]"
        FROM bills b
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        LEFT JOIN transactions t ON t.bill_id = b.id
        WHERE 1 = 1
    """
    params: list[str | int] = []
    if biller:
        sql += " AND bl.name = ?"
        params.append(biller)
    if year:
        sql += " AND strftime('%Y', b.end_date) = ?"
        params.append(year)
    if month:
        sql += " AND strftime('%Y-%m', b.end_date) = ?"
        params.append(month)

    sql += " ORDER BY b.end_date DESC, b.id DESC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def query_readings_by_bill_ids(
    conn: sqlite3.Connection, bill_ids: list[int]
) -> dict[int, list[sqlite3.Row]]:
    """Fetch meter readings grouped by bill_id for a list of bill IDs.

    Args:
        conn: Active SQLite database connection.
        bill_ids: List of bill primary key IDs.

    Returns:
        Dictionary mapping bill_id -> list of meter reading rows.
    """
    if not bill_ids:
        return {}
    placeholders = ",".join("?" for _ in bill_ids)
    rows = conn.execute(
        f"""
        SELECT
            mr.id AS reading_id,
            mr.bill_id,
            m.number AS meter_number,
            m.label AS meter_label,
            mr.usage AS "usage [DECIMAL]",
            m.unit_of_measure
        FROM meter_readings mr
        JOIN meters m ON mr.meter_id = m.id
        WHERE mr.bill_id IN ({placeholders})
        ORDER BY COALESCE(m.label, m.number), mr.id
        """,
        bill_ids,
    ).fetchall()

    grouped: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(row["bill_id"], []).append(row)
    return grouped


def list_meters_summary(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return all meters with their biller name, label, and reading counts.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of sqlite3.Row records for all meters.
    """
    return conn.execute(
        """
        SELECT
            m.id AS meter_id,
            bl.name AS biller_name,
            m.number AS meter_number,
            m.label AS meter_label,
            COUNT(mr.id) AS reading_count
        FROM meters m
        JOIN accounts a ON m.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        LEFT JOIN meter_readings mr ON mr.meter_id = m.id
        GROUP BY m.id
        ORDER BY bl.name, m.number
        """
    ).fetchall()


def update_bill_record(
    conn: sqlite3.Connection,
    bill_id: int,
    start_date_str: str,
    end_date_str: str,
    due_date_str: str,
    amount_due_str: str,
) -> None:
    """Update a bill's billing period dates, due date, and amount due.

    Args:
        conn: Active SQLite database connection.
        bill_id: Primary key of the bill to update.
        start_date_str: ISO date string (YYYY-MM-DD) or empty string.
        end_date_str: ISO date string (YYYY-MM-DD).
        due_date_str: ISO date string (YYYY-MM-DD) or empty string.
        amount_due_str: Decimal dollar string (truncated to 2 decimal places).
    """
    start_val = date.fromisoformat(start_date_str).isoformat() if start_date_str else None
    end_val = date.fromisoformat(end_date_str).isoformat()
    due_val = date.fromisoformat(due_date_str).isoformat() if due_date_str else None
    truncated_amt = Decimal(amount_due_str).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    amount_cents = int(truncated_amt * 100)

    with conn:
        conn.execute(
            """
            UPDATE bills
            SET start_date = ?, end_date = ?, due_date = ?, amount_due = ?
            WHERE id = ?
            """,
            (start_val, end_val, due_val, amount_cents, bill_id),
        )


def update_meter_reading_value(
    conn: sqlite3.Connection, reading_id: int, usage_str: str
) -> None:
    """Update a single meter reading's usage value (truncated to 2 decimal places).

    Args:
        conn: Active SQLite database connection.
        reading_id: Primary key of the meter_readings row.
        usage_str: Decimal usage string.
    """
    truncated_usage = Decimal(usage_str).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    usage_hundredths = int(truncated_usage * 100)
    with conn:
        conn.execute(
            "UPDATE meter_readings SET usage = ? WHERE id = ?",
            (usage_hundredths, reading_id),
        )


def update_meter_label(
    conn: sqlite3.Connection, meter_id: int, label: str
) -> None:
    """Set or clear the friendly display label on a utility meter.

    Args:
        conn: Active SQLite database connection.
        meter_id: Primary key of the meter row.
        label: Friendly label text (empty string sets label to NULL).
    """
    cleaned = label.strip() or None
    with conn:
        conn.execute("UPDATE meters SET label = ? WHERE id = ?", (cleaned, meter_id))


def query_monthly_biller_series(
    conn: sqlite3.Connection,
    biller: str = "",
    year: str = "",
) -> tuple[list[str], dict[str, list[float | None]]]:
    """Build aligned monthly labels and per-biller dollar series for Chart.js.

    Args:
        conn: Active SQLite database connection.
        biller: Optional biller name filter.
        year: Optional 4-digit year filter.

    Returns:
        Tuple of (sorted_year_months, {biller_name: [amount_or_none, ...]}).
    """
    sql = """
        SELECT
            strftime('%Y-%m', b.end_date) AS ym,
            bl.name AS biller_name,
            SUM(b.amount_due) / 100.0 AS total_amount
        FROM bills b
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        WHERE 1 = 1
    """
    params: list[str] = []
    if biller:
        sql += " AND bl.name = ?"
        params.append(biller)
    if year:
        sql += " AND strftime('%Y', b.end_date) = ?"
        params.append(year)

    sql += " GROUP BY ym, bl.name ORDER BY ym ASC, bl.name ASC"
    rows = conn.execute(sql, params).fetchall()

    months = sorted({row["ym"] for row in rows if row["ym"]})
    month_idx = {m: i for i, m in enumerate(months)}
    billers = sorted({row["biller_name"] for row in rows})

    series: dict[str, list[float | None]] = {
        name: [None] * len(months) for name in billers
    }
    for row in rows:
        ym = row["ym"]
        if ym in month_idx:
            series[row["biller_name"]][month_idx[ym]] = round(
                float(row["total_amount"]), 2
            )

    return months, series
