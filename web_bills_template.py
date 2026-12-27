"""HTML rendering helpers for the Bill Collector Bills & Meters management page."""

import html
import sqlite3

from web_charts import build_bills_line_chart_js


def _build_meters_table_rows(
    meters: list[sqlite3.Row], biller_filter: str, year_filter: str
) -> str:
    """Build table rows with inline label editing forms for all utility meters."""
    if not meters:
        return '<tr><td colspan="5">No utility meters found.</td></tr>'

    rows_html: list[str] = []
    for m in meters:
        label_val = m["meter_label"] or ""
        rows_html.append(
            f"<tr>"
            f"<td><strong>{html.escape(m['biller_name'])}</strong></td>"
            f"<td><code>{html.escape(m['meter_number'])}</code></td>"
            f'<td class="num">{m["reading_count"]}</td>'
            f"<td>"
            f'<form method="POST" action="/bills/update-meter" class="inline-form">'
            f'<input type="hidden" name="meter_id" value="{m["meter_id"]}">'
            f'<input type="hidden" name="biller" value="{html.escape(biller_filter)}">'
            f'<input type="hidden" name="year" value="{html.escape(year_filter)}">'
            f'<input type="text" name="label" value="{html.escape(label_val)}" placeholder="e.g. Solar Export" size="22">'
            f'<button type="submit" class="sm">Save Label</button>'
            f"</form>"
            f"</td>"
            f"</tr>"
        )
    return "\n".join(rows_html)

def _build_bills_table_rows(
    bills: list[sqlite3.Row],
    readings_by_bill: dict[int, list[sqlite3.Row]],
    biller_filter: str,
    year_filter: str,
) -> str:
    """Build editable table rows for bills and their nested meter readings."""
    if not bills:
        return '<tr><td colspan="7">No bills match the selected filters.</td></tr>'

    rows_html: list[str] = []
    for b in bills:
        bid = b["bill_id"]
        start_s = str(b["start_date"]) if b["start_date"] else ""
        end_s = str(b["end_date"]) if b["end_date"] else ""
        due_s = str(b["due_date"]) if b["due_date"] else ""
        amt_s = f"{b['amount_due']:.2f}"
        paid_badge = (
            f'<span class="badge ok">Paid {html.escape(str(b["paid_date"]))}</span>'
            if b["linked_tx_id"]
            else '<span class="badge warn">Unlinked</span>'
        )

        reading_forms: list[str] = []
        for r in readings_by_bill.get(bid, []):
            m_name = r["meter_label"] or r["meter_number"]
            reading_forms.append(
                f'<form method="POST" action="/bills/update-reading" class="inline-form" style="margin-bottom:4px;">'
                f'<input type="hidden" name="reading_id" value="{r["reading_id"]}">'
                f'<input type="hidden" name="biller" value="{html.escape(biller_filter)}">'
                f'<input type="hidden" name="year" value="{html.escape(year_filter)}">'
                f'<span class="muted">{html.escape(m_name)}:</span> '
                f'<input type="text" name="usage" value="{r["usage"]:.2f}" size="8" class="num"> '
                f'<span class="muted">{html.escape(r["unit_of_measure"])}</span> '
                f'<button type="submit" class="sm secondary">Save</button>'
                f"</form>"
            )
        readings_cell = "".join(reading_forms) if reading_forms else '<span class="muted">—</span>'

        form_id = f"bill-form-{bid}"
        rows_html.append(
            f"<tr>"
            f"<td><strong>{html.escape(b['biller_name'])}</strong><br><span class='muted'>{html.escape(b['account_number'])}</span></td>"
            f'<td><input form="{form_id}" type="date" name="start_date" value="{html.escape(start_s)}"></td>'
            f'<td><input form="{form_id}" type="date" name="end_date" value="{html.escape(end_s)}" required></td>'
            f'<td><input form="{form_id}" type="date" name="due_date" value="{html.escape(due_s)}"></td>'
            f'<td><input form="{form_id}" type="text" name="amount_due" value="{amt_s}" size="9" class="num" required></td>'
            f"<td>{readings_cell}</td>"
            f"<td>"
            f"{paid_badge}<br>"
            f'<form id="{form_id}" method="POST" action="/bills/update-bill" style="margin-top:4px;">'
            f'<input type="hidden" name="bill_id" value="{bid}">'
            f'<input type="hidden" name="biller" value="{html.escape(biller_filter)}">'
            f'<input type="hidden" name="year" value="{html.escape(year_filter)}">'
            f'<button type="submit" class="sm">Update Bill</button>'
            f"</form>"
            f"</td>"
            f"</tr>"
        )
    return "\n".join(rows_html)

def render_bills_page(
    bills: list[sqlite3.Row],
    readings_by_bill: dict[int, list[sqlite3.Row]],
    meters: list[sqlite3.Row],
    biller_names: list[str],
    chart_months: list[str],
    chart_series: dict[str, list[float | None]],
    biller_filter: str = "",
    year_filter: str = "",
    month_filter: str = "",
    banner: str = "",
) -> str:

    """Render the complete Bills & Meters management HTML page.

    Args:
        bills: Filtered bill rows with joined biller, account, and payment status.
        readings_by_bill: Meter reading rows grouped by bill_id.
        meters: Summary rows for all utility meters.
        biller_names: Distinct biller names for the filter dropdown.
        biller_filter: Active biller filter string.
        year_filter: Active 4-digit year filter string.
        banner: Optional status message displayed at the top of the page.

    Returns:
        Complete UTF-8 HTML document string.
    """
    biller_opts = ['<option value="">All Billers</option>']
    for name in biller_names:
        sel = " selected" if name == biller_filter else ""
        biller_opts.append(
            f'<option value="{html.escape(name)}"{sel}>{html.escape(name)}</option>'
        )

    meter_rows = _build_meters_table_rows(meters, biller_filter, year_filter)
    bill_rows = _build_bills_table_rows(
        bills, readings_by_bill, biller_filter, year_filter
    )
    banner_html = f'<div class="banner">{html.escape(banner)}</div>' if banner else ""
    
    has_drilldown = bool(biller_filter or year_filter or month_filter)
    if has_drilldown:
        bill_rows = _build_bills_table_rows(
            bills, readings_by_bill, biller_filter, year_filter
        )
        bills_section = f"""
        <div class="card">
          <div class="row" style="justify-content:space-between; margin-bottom:8px;">
            <h2 style="border:none; margin:0; padding:0;">Editable Bill Statements ({len(bills)} matching)</h2>
            <a href="/bills" style="font-size:13px; color:#0969da;">Clear Drill-Down</a>
          </div>
          <table>
            <thead>
              <tr>
                <th>Biller / Account</th><th>Start Date</th><th>End Date</th><th>Due Date</th>
                <th class="num">Amount Due ($)</th><th>Meter Readings</th><th>Status / Action</th>
              </tr>
            </thead>
            <tbody>{bill_rows}</tbody>
          </table>
        </div>"""
    else:
        bills_section = """
        <div class="card" style="text-align:center; color:#57606a; padding:24px;">
          <strong>Click any point on the chart above</strong> (or choose a Biller / Year / Month filter) to inspect and edit individual bills.
        </div>"""

    chart_js = build_bills_line_chart_js(chart_months, chart_series, year_filter)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Bill Collector — Bills &amp; Meters</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.6.4/dist/chart.umd.min.js"
          integrity="sha384-QNblkbyxBIEDBeWMlGbRmPym07awAt0w3j/IL6gBfgQ85NJYarUUYonyyUpT8zPS"
          crossorigin="anonymous"></script>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 20px; background: #f6f8fa; color: #1f2328; }}
    .nav {{ display: flex; gap: 12px; margin-bottom: 18px; align-items: center; flex-wrap: wrap; }}
    .nav a {{ text-decoration: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; color: #0969da; background: #fff; border: 1px solid #d0d7de; }}
    .nav a.active {{ background: #0969da; color: #fff; border-color: #0969da; }}
    .card {{ background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    h2 {{ margin-top: 0; font-size: 16px; border-bottom: 1px solid #d8dee4; padding-bottom: 8px; }}
    .chart-box {{ position: relative; height: 320px; }}
    .row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    .inline-form {{ display: inline-flex; gap: 6px; align-items: center; }}
    input[type="text"], input[type="date"], select {{ padding: 5px 8px; border: 1px solid #d0d7de; border-radius: 6px; font-size: 13px; }}
    button {{ padding: 7px 14px; border: none; border-radius: 6px; background: #0969da; color: #fff; font-weight: 600; cursor: pointer; }}
    button.sm {{ padding: 4px 10px; font-size: 12px; }}
    button.secondary {{ background: #6e7781; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 8px; border-bottom: 1px solid #eaeef2; text-align: left; vertical-align: top; }}
    th {{ background: #f6f8fa; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .muted {{ color: #57606a; font-size: 12px; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 600; }}
    .badge.ok {{ background: #dafbe1; color: #116329; }}
    .badge.warn {{ background: #fff8c5; color: #9a6700; }}
    .banner {{ background: #dafbe1; border: 1px solid #1a7f37; color: #116329; padding: 10px 14px; border-radius: 6px; margin-bottom: 14px; font-weight: 600; }}
  </style>
</head>
<body>
  <div class="nav">
    <a href="/">Overview Dashboard</a>
    <a href="/transactions">Transactions &amp; Categorizer</a>
    <a href="/bills" class="active">Bills &amp; Meters</a>
  </div>

  {banner_html}

  <div class="card">
    <h2>Filter Bill Statements</h2>
    <form method="GET" action="/bills" class="row">
      <select name="biller">{''.join(biller_opts)}</select>
      <input type="text" name="year" placeholder="Year (e.g. 2025)" value="{html.escape(year_filter)}" size="14">
      <input type="text" name="month" placeholder="Month (2025-08)" value="{html.escape(month_filter)}" size="14">
      <button type="submit">Filter</button>
      <a href="/bills"><button type="button" class="secondary">Reset</button></a>
    </form>
  </div>

  <div class="card">
    <h2>Monthly Bill Amounts by Biller (Click any point to inspect &amp; edit)</h2>
    <div class="chart-box"><canvas id="billsLineChart"></canvas></div>
  </div>

  {bills_section}

  <div class="card">
    <h2>Utility Meters &amp; Labels</h2>
    <table>
      <thead>
        <tr><th>Biller</th><th>Meter Number</th><th class="num">Readings</th><th>Friendly Label</th></tr>
      </thead>
      <tbody>{meter_rows}</tbody>
    </table>
  </div>
  {chart_js}

</body>
</html>"""
