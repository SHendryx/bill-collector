"""HTML rendering helpers for the Bill Collector visual overview landing page."""

import html
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

from db.analytics import (
    AnnualMeterUsage,
    BillerYearSummary,
    CategorySpendSummary,
    MonthlyCashFlow,
)
from web_charts import build_dashboard_charts_js


def _build_cashflow_table_parts(
    visible_cf: list[MonthlyCashFlow],
) -> tuple[str, str]:
    """Build tbody and tfoot HTML strings for the Monthly Cash Flow table."""
    cf_rows = "\n".join(
        f"<tr>"
        f'<td><a href="/transactions?month={quote(r.year_month)}">{html.escape(r.year_month)}</a></td>'
        f'<td class="num pos">${r.income:,.2f}</td>'
        f'<td class="num neg">${r.expenses:,.2f}</td>'
        f'<td class="num {"pos" if r.net_cash_flow >= 0 else "neg"}">'
        f'{"+" if r.net_cash_flow >= 0 else "-"}${abs(r.net_cash_flow):,.2f}</td>'
        f"</tr>"
        for r in visible_cf
    ) or '<tr><td colspan="4">No transaction data available.</td></tr>'

    vis_inc = sum((r.income for r in visible_cf), Decimal("0.00"))
    vis_exp = sum((r.expenses for r in visible_cf), Decimal("0.00"))
    vis_net = vis_inc - vis_exp
    cf_tfoot = (
        f"<tfoot><tr>"
        f"<th>TOTAL</th>"
        f'<th class="num pos">${vis_inc:,.2f}</th>'
        f'<th class="num neg">${vis_exp:,.2f}</th>'
        f'<th class="num {"pos" if vis_net >= 0 else "neg"}">'
        f'{"+" if vis_net >= 0 else "-"}${abs(vis_net):,.2f}</th>'
        f"</tr></tfoot>"
        if visible_cf
        else ""
    )
    return cf_rows, cf_tfoot


def _build_category_table_parts(
    primary_cats: list[CategorySpendSummary],
    sub_cats: list[CategorySpendSummary],
    selected_year: str,
) -> tuple[str, str, str]:
    """Build tbody and tfoot HTML strings for Primary and Sub-Category tables."""
    yr_query = f"&year={quote(selected_year)}" if selected_year else ""
    prim_rows = "\n".join(
        f"<tr>"
        f'<td><a href="/transactions?category={quote(r.category_name)}{yr_query}">'
        f"<strong>{html.escape(r.category_name)}</strong></a></td>"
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
        f'<td><a href="/transactions?category={quote(r.category_name)}{yr_query}">'
        f"{html.escape(r.category_name)}</a></td>"
        f'<td class="num">{r.tx_count}</td>'
        f'<td class="num">${r.total_spent:,.2f}</td>'
        f'<td class="num">{r.pct_of_spend:.1f}%</td>'
        f"</tr>"
        for r in sub_cats
    ) or '<tr><td colspan="4">No sub-category data available.</td></tr>'

    return prim_rows, prim_tfoot, sub_rows

def render_dashboard_page(
    cashflow: list[MonthlyCashFlow],
    primary_cats: list[CategorySpendSummary],
    sub_cats: list[CategorySpendSummary],
    annual_bills: list[BillerYearSummary],
    annual_usage: list[AnnualMeterUsage],
    available_years: list[str],
    selected_year: str = "",
    exclude_mortgage: bool = False,
) -> str:
    """Render the visual financial overview landing page with interactive charts."""
    year_options = [
        f'<option value="ALL"{" selected" if selected_year == "" else ""}>All Years</option>'
    ]
    for yr in available_years:
        sel = " selected" if yr == selected_year else ""
        year_options.append(
            f'<option value="{html.escape(yr)}"{sel}>{html.escape(yr)}</option>'
        )

    total_income = sum((r.income for r in cashflow), Decimal("0.00"))
    total_expenses = sum((r.expenses for r in cashflow), Decimal("0.00"))
    net_flow = total_income - total_expenses
    savings_rate = (
        ((net_flow / total_income) * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        if total_income > Decimal("0.00")
        else Decimal("0.0")
    )
    net_cls = "pos" if net_flow >= 0 else "neg"
    net_sign = "+" if net_flow >= 0 else "-"

    cf_rows, cf_tfoot = _build_cashflow_table_parts(cashflow[:18])
    prim_rows, prim_tfoot, sub_rows = _build_category_table_parts(
        primary_cats, sub_cats, selected_year
    )
    charts_script = build_dashboard_charts_js(
        cashflow, primary_cats, sub_cats, selected_year
    )

    bill_rows = "\n".join(
        f"<tr><td>{html.escape(r.year)}</td><td>{html.escape(r.biller_name)}</td>"
        f'<td class="num">{r.bill_count}</td><td class="num">${r.total_spent:,.2f}</td>'
        f'<td class="num">${r.avg_bill:,.2f}</td></tr>'
        for r in annual_bills
    ) or '<tr><td colspan="5">No bill data available.</td></tr>'

    usage_rows = "\n".join(
        f"<tr><td>{html.escape(r.year)}</td><td>{html.escape(r.biller_name)}</td>"
        f"<td>{html.escape(f'{r.meter_label} ({r.meter_number})' if r.meter_label else r.meter_number)}</td>"
        f'<td class="num">{r.reading_count}</td>'
        f'<td class="num">{r.total_usage:,.2f} {html.escape(r.unit_of_measure.value)}</td></tr>'
        for r in annual_usage
    ) or '<tr><td colspan="5">No meter usage data available.</td></tr>'

    scope_label = html.escape(selected_year) if selected_year else "All Years"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Bill Collector — Financial Overview ({scope_label})</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.6.4/dist/chart.umd.min.js"
          integrity="sha384-QNblkbyxBIEDBeWMlGbRmPym07awAt0w3j/IL6gBfgQ85NJYarUUYonyyUpT8zPS"
          crossorigin="anonymous"></script>

  <style>
    body {{ font-family: system-ui, sans-serif; margin: 20px; background: #f6f8fa; color: #1f2328; }}
    .nav {{ display: flex; gap: 12px; margin-bottom: 18px; align-items: center; flex-wrap: wrap; }}
    .nav a {{ text-decoration: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; color: #0969da; background: #fff; border: 1px solid #d0d7de; }}
    .nav a.active {{ background: #0969da; color: #fff; border-color: #0969da; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 16px; }}
    .kpi {{ background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 14px 16px; }}
    .kpi-label {{ font-size: 12px; color: #57606a; text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi-val {{ font-size: 24px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; }}
    .card {{ background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    h2 {{ margin-top: 0; font-size: 16px; border-bottom: 1px solid #d8dee4; padding-bottom: 8px; }}
    .chart-box {{ position: relative; height: 300px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 7px 8px; border-bottom: 1px solid #eaeef2; text-align: left; }}
    th {{ background: #f6f8fa; }}
    tfoot th {{ background: #f6f8fa; border-top: 2px solid #d0d7de; font-weight: 700; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .pos {{ color: #1a7f37; font-weight: 600; }}
    .neg {{ color: #cf222e; }}
    select {{ padding: 7px 12px; border: 1px solid #d0d7de; border-radius: 6px; font-size: 14px; font-weight: 600; background: #fff; }}
    a {{ color: #0969da; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <div class="nav">
    <a href="/" class="active">Overview Dashboard</a>
    <a href="/transactions">Transactions &amp; Categorizer</a>
    <a href="/bills">Bills &amp; Meters</a>
    <form method="GET" action="/" style="margin-left:auto; display:flex; gap:12px; align-items:center;">
      <label style="font-size:14px; font-weight:600; cursor:pointer; display:flex; align-items:center; gap:6px;">
        <input type="checkbox" name="exclude_mortgage" value="1"{' checked' if exclude_mortgage else ''} onchange="this.form.submit()">
        Exclude Mortgage/Rent
      </label>
      <label for="year-select" style="font-weight:600; font-size:14px;">Year:</label>
      <select id="year-select" name="year" onchange="this.form.submit()">
        {''.join(year_options)}
      </select>
    </form>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="kpi-label">Total Income ({scope_label})</div><div class="kpi-val pos">${total_income:,.2f}</div></div>
    <div class="kpi"><div class="kpi-label">Total Expenses ({scope_label})</div><div class="kpi-val neg">${total_expenses:,.2f}</div></div>
    <div class="kpi"><div class="kpi-label">Net Cash Flow ({scope_label})</div><div class="kpi-val {net_cls}">{net_sign}${abs(net_flow):,.2f}</div></div>
    <div class="kpi"><div class="kpi-label">Savings Rate</div><div class="kpi-val {net_cls}">{savings_rate:.1f}%</div></div>
  </div>

  <div class="grid">
    <div class="card">
      <h2>Spending by Primary Category ({scope_label} — Click slice to drill down)</h2>
      <div class="chart-box"><canvas id="donutChart"></canvas></div>
    </div>
    <div class="card">
      <h2>Monthly Income vs. Expenses (Click bar to inspect month)</h2>
      <div class="chart-box"><canvas id="cashflowChart"></canvas></div>
    </div>
  </div>

  <div class="card">
    <h2>Top 8 Sub-Categories ({scope_label} — Click bar to inspect transactions)</h2>
    <div class="chart-box" style="height:260px;"><canvas id="subcatChart"></canvas></div>
  </div>

  <div class="grid">
    <div class="card">
      <h2>Primary Category Rollup ({scope_label})</h2>
      <table>
        <thead><tr><th>Primary Category</th><th class="num">Txns</th><th class="num">Total Spent</th><th class="num">%</th></tr></thead>
        <tbody>{prim_rows}</tbody>
        {prim_tfoot}
      </table>
    </div>
    <div class="card">
      <h2>Monthly Cash Flow ({scope_label})</h2>
      <table>
        <thead><tr><th>Month</th><th class="num">Income</th><th class="num">Expenses</th><th class="num">Net</th></tr></thead>
        <tbody>{cf_rows}</tbody>
        {cf_tfoot}
      </table>
    </div>
  </div>

  <div class="card">
    <h2>All Sub-Categories ({scope_label})</h2>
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

  {charts_script}
</body>
</html>"""
