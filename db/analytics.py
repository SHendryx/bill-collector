"""Analytical SQL queries and summary dataclasses for utility billing and usage data."""

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from models import UnitOfMeasure


@dataclass(frozen=True)
class BillerYearSummary:
    """Represents annual spending totals and bill counts for a single biller."""

    year: str
    biller_name: str
    bill_count: int
    total_spent: Decimal
    avg_bill: Decimal


@dataclass(frozen=True)
class MonthlySpendSummary:
    """Represents total household spending across all billers for a given YYYY-MM month."""

    year_month: str
    bill_count: int
    total_spent: Decimal


@dataclass(frozen=True)
class PeriodUsageSummary:
    """Represents meter usage, billing days, and effective unit cost for a single bill."""

    biller_name: str
    meter_number: str
    meter_label: str | None
    unit_of_measure: UnitOfMeasure
    start_date: date
    end_date: date
    billing_days: int
    usage: Decimal
    bill_amount: Decimal
    daily_avg_usage: Decimal
    cost_per_unit: Decimal


@dataclass(frozen=True)
class AnnualMeterUsage:
    """Represents total annual consumption for a specific meter and unit of measure."""

    year: str
    biller_name: str
    meter_number: str
    meter_label: str | None
    unit_of_measure: UnitOfMeasure
    reading_count: int
    total_usage: Decimal


@dataclass(frozen=True)
class YoYMonthlyComparison:
    """Represents side-by-side spending across calendar years for a single month (01-12)."""

    month_num: str
    month_label: str
    totals_by_year: dict[str, Decimal]


@dataclass(frozen=True)
class CategorySpendSummary:
    """Represents total spending and transaction count for a single category."""

    category_name: str
    tx_count: int
    total_spent: Decimal
    pct_of_spend: Decimal

@dataclass(frozen=True)
class MonthlyCashFlow:
    """Represents monthly income, expenses, and net cash flow excluding transfers."""

    year_month: str
    income: Decimal
    expenses: Decimal
    net_cash_flow: Decimal

@dataclass(frozen=True)
class TransactionDetail:
    """Represents a transaction joined with account, category, and linked bill info."""

    transaction_date: date
    account_number: str
    category_name: str
    description: str
    amount: Decimal
    linked_biller: str | None


def get_spending_by_category(
    conn: sqlite3.Connection,
    year_filter: str | None = None,
    group_by_primary: bool = False,
    exclude_mortgage: bool = False,
) -> list[CategorySpendSummary]:

    """Summarize total expenses by primary category or full Primary/Subcategory path.

    Args:
        conn: Active SQLite database connection.
        year_filter: Optional 4-digit year string (e.g., '2025') to filter rows.
        group_by_primary: When True, rolls up sub-categories under their top-level parent.

    Returns:
        List of CategorySpendSummary records sorted by highest spend first.
    """
    label_expr = (
        "COALESCE(p.name, c.name, 'Uncategorized')"
        if group_by_primary
        else """
            CASE
                WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
                ELSE COALESCE(c.name, 'Uncategorized')
            END
        """
    )

    sql = f"""
        SELECT
            {label_expr} AS category_name,
            COUNT(t.id) AS tx_count,
            SUM(ABS(t.amount)) AS "total_spent [DECIMAL]"
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.id
        LEFT JOIN categories p ON c.parent_id = p.id
        WHERE t.amount < 0
          AND COALESCE(c.is_transfer, 0) = 0
    """
    params: list[str] = []
    if year_filter:
        sql += " AND strftime('%Y', t.transaction_date) = ?"
        params.append(year_filter)
    if exclude_mortgage:
        sql += " AND LOWER(COALESCE(c.name, '')) != 'mortgage/rent'"


    sql += " GROUP BY category_name ORDER BY SUM(ABS(t.amount)) DESC"
    rows = conn.execute(sql, params).fetchall()

    grand_total = sum((r["total_spent"] for r in rows), Decimal("0.00"))
    results: list[CategorySpendSummary] = []

    for row in rows:
        spent: Decimal = row["total_spent"]
        pct = (
            ((spent / grand_total) * Decimal("100")).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
            if grand_total > Decimal("0.00")
            else Decimal("0.0")
        )
        results.append(
            CategorySpendSummary(
                category_name=row["category_name"],
                tx_count=row["tx_count"],
                total_spent=spent,
                pct_of_spend=pct,
            )
        )

    return results

def get_monthly_cash_flow(
    conn: sqlite3.Connection,
    year_filter: str | None = None,
    exclude_mortgage: bool = False,
) -> list[MonthlyCashFlow]:
    """Calculate monthly income, expenses, and net cash flow excluding transfers.

    Args:
        conn: Active SQLite database connection.
        year_filter: Optional 4-digit year string (e.g., '2025') to filter rows.
        exclude_mortgage: When True, excludes 'Mortgage/Rent' transactions.

    Returns:
        List of MonthlyCashFlow records ordered newest month first.
    """
    sql = """
        SELECT
            strftime('%Y-%m', t.transaction_date) AS year_month,
            SUM(CASE WHEN t.amount > 0 THEN t.amount ELSE 0 END) AS "income [DECIMAL]",
            SUM(CASE WHEN t.amount < 0 THEN ABS(t.amount) ELSE 0 END) AS "expenses [DECIMAL]"
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.id
        WHERE COALESCE(c.is_transfer, 0) = 0
    """
    params: list[str] = []
    if year_filter:
        sql += " AND strftime('%Y', t.transaction_date) = ?"
        params.append(year_filter)
    if exclude_mortgage:
        sql += " AND LOWER(COALESCE(c.name, '')) != 'mortgage/rent'"

    sql += " GROUP BY year_month ORDER BY year_month DESC"
    rows = conn.execute(sql, params).fetchall()
    return [
        MonthlyCashFlow(
            year_month=row["year_month"],
            income=row["income"],
            expenses=row["expenses"],
            net_cash_flow=row["income"] - row["expenses"],
        )
        for row in rows
    ]

def get_recent_transactions(
    conn: sqlite3.Connection,
    limit: int = 20,
    category_filter: str | None = None,
) -> list[TransactionDetail]:
    """Retrieve recent transactions with full category paths and linked biller info.

    Args:
        conn: Active SQLite database connection.
        limit: Maximum number of rows to return.
        category_filter: Optional case-insensitive substring filter on category path.

    Returns:
        List of TransactionDetail records sorted newest first.
    """
    full_cat_expr = """
        CASE
            WHEN p.id IS NOT NULL THEN p.name || '/' || c.name
            ELSE COALESCE(c.name, 'Uncategorized')
        END
    """

    sql = f"""
        SELECT
            t.transaction_date AS "transaction_date [DATE]",
            a.number AS account_number,
            {full_cat_expr} AS category_name,
            t.description AS description,
            t.amount AS "amount [DECIMAL]",
            bl.name AS linked_biller
        FROM transactions t
        JOIN accounts a ON t.account_id = a.id
        LEFT JOIN categories c ON t.category_id = c.id
        LEFT JOIN categories p ON c.parent_id = p.id
        LEFT JOIN bills b ON t.bill_id = b.id
        LEFT JOIN accounts ba ON b.account_id = ba.id
        LEFT JOIN billers bl ON ba.biller_id = bl.id
    """
    params: list[str | int] = []
    if category_filter:
        sql += f" WHERE LOWER({full_cat_expr}) LIKE LOWER(?)"
        params.append(f"%{category_filter}%")

    sql += " ORDER BY t.transaction_date DESC, t.id DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    return [
        TransactionDetail(
            transaction_date=row["transaction_date"],
            account_number=row["account_number"],
            category_name=row["category_name"],
            description=row["description"],
            amount=row["amount"],
            linked_biller=row["linked_biller"],
        )
        for row in rows
    ]
    

def get_yoy_monthly_spending(
    conn: sqlite3.Connection,
    biller_name: str | None = None,
) -> tuple[list[str], list[YoYMonthlyComparison]]:
    """Build a side-by-side monthly spending matrix across all years in the database.

    Args:
        conn: Active SQLite database connection.
        biller_name: Optional case-insensitive biller name filter (e.g., 'SMUD').

    Returns:
        A tuple of (sorted_years, comparisons) where sorted_years is a list of
        4-digit year strings (e.g., ['2024', '2025', '2026']) and comparisons is
        a 12-item list ordered from January ('01') to December ('12').
    """
    month_names = {
        "01": "Jan",
        "02": "Feb",
        "03": "Mar",
        "04": "Apr",
        "05": "May",
        "06": "Jun",
        "07": "Jul",
        "08": "Aug",
        "09": "Sep",
        "10": "Oct",
        "11": "Nov",
        "12": "Dec",
    }

    sql = """
        SELECT
            strftime('%Y', b.end_date) AS year,
            strftime('%m', b.end_date) AS month_num,
            SUM(b.amount_due) AS "total_spent [DECIMAL]"
        FROM bills b
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
    """
    params: tuple[str, ...] = ()
    if biller_name is not None:
        sql += " WHERE LOWER(bl.name) = LOWER(?)"
        params = (biller_name,)

    sql += " GROUP BY year, month_num ORDER BY month_num, year"
    rows = conn.execute(sql, params).fetchall()

    years_set: set[str] = set()
    matrix: dict[str, dict[str, Decimal]] = {m: {} for m in month_names}

    for row in rows:
        yr: str = row["year"]
        mo: str = row["month_num"]
        years_set.add(yr)
        matrix[mo][yr] = row["total_spent"]

    sorted_years = sorted(years_set)
    comparisons = [
        YoYMonthlyComparison(
            month_num=mo,
            month_label=label,
            totals_by_year=matrix[mo],
        )
        for mo, label in month_names.items()
    ]
    return sorted_years, comparisons

def get_annual_spending_by_biller(
    conn: sqlite3.Connection,
) -> list[BillerYearSummary]:
    """Calculate total bills, total spend, and average bill per year and biller.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of BillerYearSummary records ordered by year descending, then total spent.
    """
    rows = conn.execute(
        """
        SELECT
            strftime('%Y', b.end_date) AS year,
            bl.name AS biller_name,
            COUNT(b.id) AS bill_count,
            SUM(b.amount_due) AS "total_spent [DECIMAL]",
            CAST(ROUND(AVG(b.amount_due)) AS INTEGER) AS "avg_bill [DECIMAL]"
        FROM bills b
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        GROUP BY year, bl.name
        ORDER BY year DESC, SUM(b.amount_due) DESC
        """
    ).fetchall()

    return [
        BillerYearSummary(
            year=row["year"],
            biller_name=row["biller_name"],
            bill_count=row["bill_count"],
            total_spent=row["total_spent"],
            avg_bill=row["avg_bill"],
        )
        for row in rows
    ]


def get_monthly_spending_summary(
    conn: sqlite3.Connection,
) -> list[MonthlySpendSummary]:
    """Calculate total combined spending across all billers grouped by YYYY-MM.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of MonthlySpendSummary records ordered chronologically newest first.
    """
    rows = conn.execute(
        """
        SELECT
            strftime('%Y-%m', end_date) AS year_month,
            COUNT(id) AS bill_count,
            SUM(amount_due) AS "total_spent [DECIMAL]"
        FROM bills
        GROUP BY year_month
        ORDER BY year_month DESC
        """
    ).fetchall()

    return [
        MonthlySpendSummary(
            year_month=row["year_month"],
            bill_count=row["bill_count"],
            total_spent=row["total_spent"],
        )
        for row in rows
    ]


def get_meter_usage_and_unit_cost(
    conn: sqlite3.Connection,
    biller_name: str | None = None,
) -> list[PeriodUsageSummary]:
    """Calculate usage, daily averages, and effective cost per unit for metered bills.

    Args:
        conn: Active SQLite database connection.
        biller_name: Optional case-insensitive biller name filter (e.g., 'SMUD').

    Returns:
        List of PeriodUsageSummary records ordered by billing end_date descending.
    """
    base_sql = """
        SELECT
            bl.name AS biller_name,
            m.number AS meter_number,
            m.label AS meter_label,
            m.unit_of_measure AS "unit_of_measure [UNIT_OF_MEASURE]",
            b.start_date AS "start_date [DATE]",
            b.end_date AS "end_date [DATE]",
            CAST(julianday(b.end_date) - julianday(b.start_date) + 1 AS INTEGER) AS billing_days,
            mr.usage AS "usage [DECIMAL]",
            b.amount_due AS "bill_amount [DECIMAL]"
        FROM meter_readings mr
        JOIN bills b ON mr.bill_id = b.id
        JOIN meters m ON mr.meter_id = m.id
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
    """
    params: tuple[str, ...] = ()
    if biller_name is not None:
        base_sql += " WHERE LOWER(bl.name) = LOWER(?)"
        params = (biller_name,)

    base_sql += " ORDER BY b.end_date DESC, m.number"
    rows = conn.execute(base_sql, params).fetchall()

    results: list[PeriodUsageSummary] = []
    for row in rows:
        days = max(row["billing_days"], 1)
        usage: Decimal = row["usage"]
        amount: Decimal = row["bill_amount"]

        daily_avg = (usage / Decimal(days)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        unit_cost = (
            (amount / usage).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            if usage > Decimal("0.00")
            else Decimal("0.0000")
        )

        results.append(
            PeriodUsageSummary(
                biller_name=row["biller_name"],
                meter_number=row["meter_number"],
                meter_label=row["meter_label"],
                unit_of_measure=row["unit_of_measure"],
                start_date=row["start_date"],
                end_date=row["end_date"],
                billing_days=days,
                usage=usage,
                bill_amount=amount,
                daily_avg_usage=daily_avg,
                cost_per_unit=unit_cost,
            )
        )

    return results


def get_annual_usage_by_meter(
    conn: sqlite3.Connection,
) -> list[AnnualMeterUsage]:
    """Aggregate total annual consumption per meter and unit of measure.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of AnnualMeterUsage records ordered by year descending, then biller.
    """
    rows = conn.execute(
        """
        SELECT
            strftime('%Y', b.end_date) AS year,
            bl.name AS biller_name,
            m.number AS meter_number,
            m.label AS meter_label,
            m.unit_of_measure AS "unit_of_measure [UNIT_OF_MEASURE]",
            COUNT(mr.id) AS reading_count,
            SUM(mr.usage) AS "total_usage [DECIMAL]"
        FROM meter_readings mr
        JOIN bills b ON mr.bill_id = b.id
        JOIN meters m ON mr.meter_id = m.id
        JOIN accounts a ON b.account_id = a.id
        JOIN billers bl ON a.biller_id = bl.id
        GROUP BY year, bl.name, m.number, m.label, m.unit_of_measure
        ORDER BY year DESC, bl.name, m.number
        """
    ).fetchall()

    return [
        AnnualMeterUsage(
            year=row["year"],
            biller_name=row["biller_name"],
            meter_number=row["meter_number"],
            meter_label=row["meter_label"],
            unit_of_measure=row["unit_of_measure"],
            reading_count=row["reading_count"],
            total_usage=row["total_usage"],
        )
        for row in rows
    ]


def get_available_transaction_years(conn: sqlite3.Connection) -> list[str]:
    """Return all distinct 4-digit years present in the transactions table, newest first.

    Args:
        conn: Active SQLite database connection.

    Returns:
        List of 4-digit year strings (e.g., ['2026', '2025']).
    """
    rows = conn.execute(
        """
        SELECT DISTINCT strftime('%Y', transaction_date) AS year
        FROM transactions
        ORDER BY year DESC
        """
    ).fetchall()
    return [row["year"] for row in rows if row["year"]]
