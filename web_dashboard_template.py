"""HTML rendering helpers for the Bill Collector summary dashboard page."""

import html
from decimal import Decimal
from urllib.parse import quote

from db.analytics import (
    AnnualMeterUsage,
    BillerYearSummary,
    CategorySpendSummary,
    MonthlyCashFlow,
)


def render_dashboard_page(
    cashflow: list[MonthlyCashFlow],
    primary_cats: list[CategorySpendSummary],
    sub_cats: list[CategorySpendSummary],
    annual_bills: list[BillerYearSummary],
    annual_usage: list[AnnualMeterUsage],
    year_filter: str = "",
) -> str:
    """Render the complete HTML summary dashboard with cash-flow and utility tables.

    Args:
        cashflow: Monthly income vs. expense records.
        primary_cats: Expense totals rolled up by top-level Primary category.
        sub_cats: Expense totals broken down by full Primary/Subcategory path.
        annual_bills: Annual spending totals grouped by biller.
        annual_usage: Annual meter consumption grouped by meter and unit.
        year_filter: Optional 4-digit year filter currently active.

    Returns:
        Complete UTF-8 HTML document string.
    """
    visible_cf = cashflow[:18]

    cf_rows = "\n".join(
        f"<tr>"
        f'<td><a href="/?month={quote(r.year_month)}">{html.escape(r.year_month)}</a></td>'
        f'<td class="num pos">${r.income:,.2f}</td>'
        f'<td class="num neg">${r.expenses:,.2f}</td>'
        f'<td class="num {"pos" if r.net_cash_flow >= 0 else "neg"}">'
        f'{"+" if r.net_cash_flow >= 0 else "-"}${abs(r.net_cash_flow):,.2f}</td>'
        f"</tr>"
        for r in visible_cf
    ) or '<tr><td colspan="4">No transaction data available.</td></tr>'

    tot_income = sum((r.income for r in visible_cf), Decimal("0.00"))
    tot_expenses = sum((r.expenses for r in visible_cf), Decimal("0.00"))
    tot_net = tot_income - tot_expenses
    cf_net_cls = "pos" if tot_net >= 0 else "neg"
    cf_net_sign = "+" if tot_net >= 0 else "-"

    cf_tfoot = (
        f"<tfoot><tr>"
        f"<th>TOTAL</th>"
        f'<th class="num pos">${tot_income:,.2f}</th>'
        f'<th class="num neg">${tot_expenses:,.2f}</th>'
        f'<th class="num {cf_net_cls}">{cf_net_sign}${abs(tot_net):,.2f}</th>'
        f"</tr></tfoot>"
        if visible_cf
        else ""
    )

    prim_rows = "\n".join(
        f"<tr>"
        f'<td><a href="/?category={quote(r.category_name)}">{html.escape(r.category_name)}</a></td>'
        f'<td class="num">{r.tx_count}</td>'
        f'<td class="num">${r.total_spent:,.2f}</td>'
        f'<td class="num">{r.pct_of_spend:.1f}%</td>'
        f"</tr>"
        for r in primary_cats
    ) or '<tr><td colspan="4">No category data available.</td></tr>'

    tot_prim_txns = sum(r.tx_count for r in primary_cats)
    tot_prim_spent = sum((r.total_spent for r in primary_cats), Decimal("0.00"))

    prim_tfoot = (
        f"<tfoot><tr>"
        f"<th>TOTAL</th>"
        f'<th class="num">{tot_prim_txns}</th>'
        f'<th class="num">${tot_prim_spent:,.2f}</th>'
        f'<th class="num">100.0%</th>'
        f"</tr></tfoot>"
        if primary_cats
        else ""
    )

    sub_rows = "\n".join(
        f"<tr>"
        f'<td><a href="/?category={quote(r.category_name)}">{html.escape(r.category_name)}</a></td>'
        f'<td class="num">{r.tx_count}</td>'
        f'<td class="num">${r.total_spent:,.2f}</td>'
        f'<td class="num">{r.pct_of_spend:.1f}%</td>'
        f"</tr>"
        for r in sub_cats
    ) or '<tr><td colspan="4">No sub-category data available.</td></tr>'

    bill_rows = "\n".join(
        f"<tr>"
        f"<td>{html.escape(r.year)}</td>"
        f"<td>{html.escape(r.biller_name)}</td>"
        f'<td class="num">{r.bill_count}</td>'
        f'<td class="num">${r.total_spent:,.2f}</td>'
        f'<td class="num">${r.avg_bill:,.2f}</td>'
        f"</tr>"
        for r in annual_bills
    ) or '<tr><td colspan="5">No bill data available.</td></tr>'

    usage_rows = "\n".join(
        f"<tr>"
        f"<td>{html.escape(r.year)}</td>"
        f"<td>{html.escape(r.biller_name)}</td>"
        f"<td>{html.escape(f'{r.meter_label} ({r.meter_number})' if r.meter_label else r.meter_number)}</td>"
        f'<td class="num">{r.reading_count}</td>'
        f'<td class="num">{r.total_usage:,.2f} {html.escape(r.unit_of_measure.value)}</td>'
        f"</tr>"
        for r in annual_usage
    ) or '<tr><td colspan="5">No meter usage data available.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Bill Collector — Summary Dashboard</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 20px; background: #f6f8fa; color: #1f2328; }}
    .nav {{ display: flex; gap: 12px; margin-bottom: 18px; align-items: center; }}
    .nav a {{ text-decoration: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; color: #0969da; background: #fff; border: 1px solid #d0d7de; }}
    .nav a.active {{ background: #0969da; color: #fff; border-color: #0969da; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; }}
    .card {{ background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    h2 {{ margin-top: 0; font-size: 16px; border-bottom: 1px solid #d8dee4; padding-bottom: 8px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 7px 8px; border-bottom: 1px solid #eaeef2; text-align: left; }}
    th {{ background: #f6f8fa; }}
    tfoot th {{ background: #f6f8fa; border-top: 2px solid #d0d7de; font-weight: 700; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .pos {{ color: #1a7f37; font-weight: 600; }}
    .neg {{ color: #cf222e; }}
    input[type="text"] {{ padding: 6px 10px; border: 1px solid #d0d7de; border-radius: 6px; }}
    button {{ padding: 6px 12px; border: none; border-radius: 6px; background: #0969da; color: #fff; font-weight: 600; cursor: pointer; }}
    a {{ color: #0969da; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <div class="nav">
    <a href="/">Transactions &amp; Categorizer</a>
    <a href="/dashboard" class="active">Summary Dashboard</a>
    <form method="GET" action="/dashboard" style="margin-left:auto; display:flex; gap:8px;">
      <input type="text" name="year" placeholder="Filter Year (e.g. 2025)" value="{html.escape(year_filter)}" size="18">
      <button type="submit">Apply</button>
      <a href="/dashboard" style="padding:6px 10px;">Reset</a>
    </form>
  </div>

  <div class="grid">
    <div class="card">
      <h2>Primary Category Rollup (Expenses)</h2>
      <table>
        <thead><tr><th>Primary Category</th><th class="num">Txns</th><th class="num">Total Spent</th><th class="num">%</th></tr></thead>
        <tbody>{prim_rows}</tbody>
        {prim_tfoot}
      </table>
    </div>
    <div class="card">
      <h2>Monthly Cash Flow (Excludes Transfers)</h2>
      <table>
        <thead><tr><th>Month</th><th class="num">Income</th><th class="num">Expenses</th><th class="num">Net</th></tr></thead>
        <tbody>{cf_rows}</tbody>
        {cf_tfoot}
      </table>
    </div>
  </div>

  <div class="card">
    <h2>Detailed Sub-Category Spending (Click any category to inspect rows)</h2>
    <table>
      <thead><tr><th>Category Path</th><th class="num">Txns</th><th class="num">Total Spent</th><th class="num">%</th></tr></thead>
      <tbody>{sub_rows}</tbody>
    </table>
  </div>

  <div class="grid">
    <div class="card">
      <h2>Annual Bill Statements by Biller</h2>
      <table>
        <thead><tr><th>Year</th><th>Biller</th><th class="num">Bills</th><th class="num">Total</th><th class="num">Avg</th></tr></thead>
        <tbody>{bill_rows}</tbody>
      </table>
    </div>
    <div class="card">
      <h2>Annual Utility Meter Usage</h2>
      <table>
        <thead><tr><th>Year</th><th>Biller</th><th>Meter</th><th class="num">Bills</th><th class="num">Total Usage</th></tr></thead>
        <tbody>{usage_rows}</tbody>
      </table>
    </div>
  </div>
</body>
</html>"""
