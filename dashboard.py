"""CLI terminal dashboard for viewing formatted utility spending and usage tables."""

import argparse
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from db import DEFAULT_DB_PATH, get_connection
from db.analytics import (
    get_annual_spending_by_biller,
    get_annual_usage_by_meter,
    get_meter_usage_and_unit_cost,
    get_monthly_cash_flow,
    get_monthly_spending_summary,
    get_recent_transactions,
    get_spending_by_category,
    get_yoy_monthly_spending,
)


def _format_meter(number: str, label: str | None) -> str:
    """Format a meter's human-readable label alongside its serial number.

    Args:
        number: Utility meter serial number.
        label: Optional descriptive meter label.

    Returns:
        Formatted string such as 'Grid Consumption (4444444)' or '4444444'.
    """
    return f"{label} ({number})" if label else number


def _print_table(
    title: str, headers: list[str], rows: list[list[str]], right_align: set[int]
) -> None:
    """Render an aligned ASCII table with column headers and clean borders.

    Args:
        title: Section banner displayed above the table.
        headers: Column header labels.
        rows: Matrix of formatted cell strings.
        right_align: Set of zero-based column indices to right-align (numbers/currency).
    """
    print(f"\n{title}")
    if not rows:
        print("  (No data available)")
        return

    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    def format_row(cells: list[str]) -> str:
        parts = [
            cell.rjust(widths[i]) if i in right_align else cell.ljust(widths[i])
            for i, cell in enumerate(cells)
        ]
        return "  " + " | ".join(parts)

    separator = "  " + "-+-".join("-" * w for w in widths)
    print(format_row(headers))
    print(separator)
    for row in rows:
        print(format_row(row))


def render_dashboard(
    db_path: Path,
    year_filter: str | None = None,
    biller_filter: str | None = None,
    recent_limit: int = 12,
) -> None:
    """Query SQLite analytics and print formatted tables to the terminal.

    Args:
        db_path: Path to the SQLite database file.
        year_filter: Optional 4-digit year string (e.g., '2026') to filter rows.
        biller_filter: Optional case-insensitive biller name filter (e.g., 'SMUD').
        recent_limit: Maximum number of rows shown in monthly and per-bill tables.
    """
    with closing(get_connection(db_path)) as conn:
        annual_spend = get_annual_spending_by_biller(conn)
        yoy_years, yoy_rows = get_yoy_monthly_spending(conn, biller_name=biller_filter)
        monthly_spend = get_monthly_spending_summary(conn)
        annual_usage = get_annual_usage_by_meter(conn)
        period_usage = get_meter_usage_and_unit_cost(conn, biller_name=biller_filter)

    if year_filter:
        annual_spend = [r for r in annual_spend if r.year == year_filter]
        monthly_spend = [
            r for r in monthly_spend if r.year_month.startswith(year_filter)
        ]
        annual_usage = [r for r in annual_usage if r.year == year_filter]
        period_usage = [r for r in period_usage if str(r.end_date.year) == year_filter]

    if biller_filter:
        target = biller_filter.lower()
        annual_spend = [r for r in annual_spend if r.biller_name.lower() == target]
        annual_usage = [r for r in annual_usage if r.biller_name.lower() == target]

    _print_table(
        "=== ANNUAL SPENDING BY BILLER ===",
        ["Year", "Biller", "Bills", "Total Spent", "Avg Bill"],
        [
            [
                r.year,
                r.biller_name,
                str(r.bill_count),
                f"${r.total_spent:,.2f}",
                f"${r.avg_bill:,.2f}",
            ]
            for r in annual_spend
        ],
        right_align={2, 3, 4},
    )

    if yoy_years:
        yoy_headers = ["Month", *yoy_years]
        show_diff = len(yoy_years) >= 2
        if show_diff:
            yoy_headers.append(f"Diff ({yoy_years[-2]}->{yoy_years[-1]})")

        formatted_yoy: list[list[str]] = []
        col_totals: dict[str, Decimal] = {yr: Decimal("0.00") for yr in yoy_years}

        for comp in yoy_rows:
            row_cells = [comp.month_label]
            for yr in yoy_years:
                val = comp.totals_by_year.get(yr)
                if val is not None:
                    col_totals[yr] += val
                    row_cells.append(f"${val:,.2f}")
                else:
                    row_cells.append("-")

            if show_diff:
                prev_val = comp.totals_by_year.get(yoy_years[-2])
                curr_val = comp.totals_by_year.get(yoy_years[-1])
                if prev_val is not None and curr_val is not None:
                    diff = curr_val - prev_val
                    sign = "+" if diff >= Decimal("0.00") else "-"
                    row_cells.append(f"{sign}${abs(diff):,.2f}")
                else:
                    row_cells.append("-")

            formatted_yoy.append(row_cells)

        total_row = ["TOTAL", *[f"${col_totals[yr]:,.2f}" for yr in yoy_years]]
        if show_diff:
            total_row.append("")
        formatted_yoy.append(total_row)

        scope = f" ({biller_filter.upper()})" if biller_filter else " (ALL BILLERS)"
        _print_table(
            f"=== YEAR-OVER-YEAR MONTHLY SPENDING{scope} ===",
            yoy_headers,
            formatted_yoy,
            right_align=set(range(1, len(yoy_headers))),
        )

    _print_table(
        f"=== MONTHLY HOUSEHOLD SPEND (LAST {recent_limit} MONTHS) ===",
        ["Month", "Bills", "Total Spent"],
        [
            [r.year_month, str(r.bill_count), f"${r.total_spent:,.2f}"]
            for r in monthly_spend[:recent_limit]
        ],
        right_align={1, 2},
    )

    _print_table(
        "=== ANNUAL USAGE BY METER ===",
        ["Year", "Biller", "Meter", "Bills", "Total Usage", "Unit"],
        [
            [
                r.year,
                r.biller_name,
                _format_meter(r.meter_number, r.meter_label),
                str(r.reading_count),
                f"{r.total_usage:,.2f}", 
                f"{r.unit_of_measure.value}",
            ]
            for r in annual_usage
        ],
        right_align={3, 4},
    )

    _print_table(
        f"=== RECENT METERED BILLS & UNIT COSTS (LAST {recent_limit}) ===",
        ["Period End", "Biller", "Meter", "Days", "Usage", "Daily Avg", "Bill", "Cost/Unit"],
        [
            [
                str(r.end_date),
                r.biller_name,
                _format_meter(r.meter_number, r.meter_label),
                str(r.billing_days),
                f"{r.usage:,.2f} {r.unit_of_measure.value}",
                f"{r.daily_avg_usage:,.2f}/day",
                f"${r.bill_amount:,.2f}",
                f"${r.cost_per_unit:.4f}/{r.unit_of_measure.value}",
            ]
            for r in period_usage[:recent_limit]
        ],
        right_align={3, 4, 5, 6},
    )
    print()


def render_cashflow_dashboard(
    db_path: Path,
    year_filter: str | None = None,
    category_filter: str | None = None,
    recent_limit: int = 20,
) -> None:
    """Query transaction analytics and print cash-flow, category, and ledger tables.

    Args:
        db_path: Path to the SQLite database file.
        year_filter: Optional 4-digit year string (e.g., '2025') to filter rows.
        category_filter: Optional substring filter for recent transactions by category.
        recent_limit: Maximum number of rows shown in recent transactions.
    """
    with closing(get_connection(db_path)) as conn:
        cashflow = get_monthly_cash_flow(conn, year_filter=year_filter)
        categories = get_spending_by_category(conn, year_filter=year_filter)
        recent_txs = get_recent_transactions(
            conn, limit=recent_limit, category_filter=category_filter
        )

    _print_table(
        "=== MONTHLY CASH FLOW (INCOME VS. EXPENSES) ===",
        ["Month", "Income", "Expenses", "Net Cash Flow"],
        [
            [
                r.year_month,
                f"${r.income:,.2f}",
                f"${r.expenses:,.2f}",
                f"{'+' if r.net_cash_flow >= 0 else '-'}${abs(r.net_cash_flow):,.2f}",
            ]
            for r in cashflow
        ],
        right_align={1, 2, 3},
    )

    _print_table(
        "=== SPENDING BY CATEGORY ===",
        ["Category", "Txns", "Total Spent", "% of Spend"],
        [
            [
                r.category_name,
                str(r.tx_count),
                f"${r.total_spent:,.2f}",
                f"{r.pct_of_spend:.1f}%",
            ]
            for r in categories
        ],
        right_align={1, 2, 3},
    )

    _print_table(
        f"=== RECENT TRANSACTIONS (LAST {recent_limit}) ===",
        ["Date", "Category", "Description", "Amount", "Linked Bill"],
        [
            [
                str(r.transaction_date),
                r.category_name,
                r.description[:42] + "..." if len(r.description) > 45 else r.description,
                f"{'+' if r.amount >= 0 else '-'}${abs(r.amount):,.2f}",
                r.linked_biller or "-",
            ]
            for r in recent_txs
        ],
        right_align={3},
    )
    print()


def main() -> None:
    """Parse CLI arguments and display the utility billing or cash-flow dashboard."""
    parser = argparse.ArgumentParser(
        description="Display formatted utility spending, usage, and cash-flow analytics."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite database file (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--cashflow",
        action="store_true",
        help="Display bank cash-flow, category spending, and recent transactions.",
    )
    parser.add_argument(
        "--year",
        type=str,
        default=None,
        help="Filter results to a specific 4-digit year (e.g., 2025, 2026).",
    )
    parser.add_argument(
        "--biller",
        type=str,
        default=None,
        help="Filter utility dashboard to a single biller (e.g., SMUD, PG&E).",
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Filter cash-flow transactions by category substring (e.g., Food, Utilities).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=12,
        help="Number of recent rows to display (default: 12).",
    )
    args = parser.parse_args()

    if args.cashflow:
        render_cashflow_dashboard(
            args.db,
            year_filter=args.year,
            category_filter=args.category,
            recent_limit=args.limit,
        )
    else:
        render_dashboard(
            args.db,
            year_filter=args.year,
            biller_filter=args.biller,
            recent_limit=args.limit,
        )


if __name__ == "__main__":
    main()
