"""HTML rendering helpers for the Bill Collector local web interface."""

import html
import sqlite3
from decimal import Decimal


def render_categorizer_page(
    rows: list[sqlite3.Row],
    categories: list[str],
    search: str = "",
    category: str = "",
    account: str = "",
    year: str = "",
    month: str = "",
    banner: str = "",
) -> str:
    """Render the HTML page for browsing, filtering, and recategorizing transactions.

    Args:
        rows: Queried transaction rows with joined account, category, and biller labels.
        categories: Sorted list of 'Primary' and 'Primary/Subcategory' strings.
        search: Current description search filter text.
        category: Current category filter text.
        account: Current account filter text.
        year: Current 4-digit year filter text.
        month: Current 7-character year-month filter text (YYYY-MM).
        banner: Optional status message displayed at the top of the page.

    Returns:
        Complete UTF-8 HTML document string.
    """
    datalist_opts = "\n".join(
        f'<option value="{html.escape(cat)}">' for cat in categories
    )
    cat_filter_opts = ['<option value="">All Categories</option>']
    for cat in categories:
        sel = " selected" if cat.lower() == category.lower() else ""
        cat_filter_opts.append(
            f'<option value="{html.escape(cat)}"{sel}>{html.escape(cat)}</option>'
        )

    table_rows: list[str] = []
    total_shown = Decimal("0.00")
    for r in rows:
        amt: Decimal = r["amount"]
        total_shown += amt
        amt_cls = "pos" if amt >= 0 else "neg"
        sign = "+" if amt >= 0 else "-"
        linked = html.escape(r["linked_biller"]) if r["linked_biller"] else "-"
        table_rows.append(
            f"<tr>"
            f'<td><input type="checkbox" name="tx_id" value="{r["id"]}"></td>'
            f"<td>{html.escape(str(r['transaction_date']))}</td>"
            f"<td>{html.escape(r['account_label'])}</td>"
            f'<td><span class="badge">{html.escape(r["category_path"])}</span></td>'
            f'<td class="desc">{html.escape(r["description"])}</td>'
            f'<td class="num {amt_cls}">{sign}${abs(amt):,.2f}</td>'
            f"<td>{linked}</td>"
            f"</tr>"
        )

    banner_html = f'<div class="banner">{html.escape(banner)}</div>' if banner else ""
    body_rows = (
        "\n".join(table_rows)
        if table_rows
        else '<tr><td colspan="7">No matching transactions found.</td></tr>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Bill Collector — Transaction Categorizer</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 20px; background: #f6f8fa; color: #1f2328; }}
    .card {{ background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 14px; margin-bottom: 14px; }}
    .row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    input[type="text"], select {{ padding: 6px 10px; border: 1px solid #d0d7de; border-radius: 6px; font-size: 14px; }}
    button {{ padding: 7px 14px; border: none; border-radius: 6px; background: #0969da; color: #fff; font-weight: 600; cursor: pointer; }}
    button.secondary {{ background: #6e7781; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; }}
    th, td {{ padding: 8px 10px; border-bottom: 1px solid #d8dee4; text-align: left; }}
    th {{ background: #f6f8fa; position: sticky; top: 0; }}
    tr:hover {{ background: #f3f6fa; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .pos {{ color: #1a7f37; font-weight: 600; }}
    .neg {{ color: #cf222e; }}
    .badge {{ background: #ddf4ff; color: #0969da; padding: 2px 8px; border-radius: 12px; font-size: 12px; white-space: nowrap; }}
    .banner {{ background: #dafbe1; border: 1px solid #1a7f37; color: #116329; padding: 10px 14px; border-radius: 6px; margin-bottom: 14px; font-weight: 600; }}
    .desc {{ max-width: 460px; word-break: break-word; }}
  </style>
  <script>
    function toggleAll(source) {{
      document.querySelectorAll('input[name="tx_id"]').forEach(cb => cb.checked = source.checked);
    }}
  </script>
</head>
<body>
  <div style="display:flex; gap:12px; margin-bottom:16px;">
    <a href="/" style="padding:8px 14px; border-radius:6px; font-weight:600; background:#fff; color:#0969da; border:1px solid #d0d7de; text-decoration:none;">Overview Dashboard</a>
    <a href="/transactions" style="padding:8px 14px; border-radius:6px; font-weight:600; background:#0969da; color:#fff; text-decoration:none;">Transactions &amp; Categorizer</a>
    <a href="/bills" style="padding:8px 14px; border-radius:6px; font-weight:600; background:#fff; color:#0969da; border:1px solid #d0d7de; text-decoration:none;">Bills &amp; Meters</a>
  </div>
  <h1>Bill Collector — Transaction Categorizer</h1>
  {banner_html}
  <div class="card">
    <form method="GET" action="/transactions" class="row">
      <input type="text" name="search" placeholder="Search merchant..." value="{html.escape(search)}" size="26">
      <select name="category">{''.join(cat_filter_opts)}</select>
      <input type="text" name="account" placeholder="Account..." value="{html.escape(account)}" size="18">
      <input type="text" name="year" placeholder="Year (2025)" value="{html.escape(year)}" size="11">
      <input type="text" name="month" placeholder="Month (2025-01)" value="{html.escape(month)}" size="15">
      <button type="submit">Filter</button>
      <a href="/transactions"><button type="button" class="secondary">Reset</button></a>
    </form>
  </div>
  <form method="POST" action="/recategorize">
    <input type="hidden" name="search" value="{html.escape(search)}">
    <input type="hidden" name="category" value="{html.escape(category)}">
    <input type="hidden" name="account" value="{html.escape(account)}">
    <input type="hidden" name="year" value="{html.escape(year)}">
    <input type="hidden" name="month" value="{html.escape(month)}">
    <div class="card row">
      <strong>Assign Category:</strong>
      <input type="text" name="new_category" list="cat_list" placeholder="e.g. Food & Drink/Groceries" size="28" required>
      <datalist id="cat_list">{datalist_opts}</datalist>
      <label><input type="checkbox" name="save_rule" value="1"> Save keyword rule (from Search box)</label>
      <button type="submit">Update Checked Rows</button>
      <span style="margin-left:auto; color:#57606a;">Showing {len(rows)} rows (Net: ${total_shown:,.2f})</span>
    </div>
    <table>
      <thead>
        <tr>
          <th><input type="checkbox" onclick="toggleAll(this)" title="Select all"></th>
          <th>Date</th><th>Account</th><th>Category</th><th>Description</th><th class="num">Amount</th><th>Linked Bill</th>
        </tr>
      </thead>
      <tbody>{body_rows}</tbody>
    </table>
  </form>
</body>
</html>"""