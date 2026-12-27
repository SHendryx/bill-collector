"""Chart.js JavaScript generator for the Bill Collector overview dashboard."""

import json

from db.analytics import CategorySpendSummary, MonthlyCashFlow


def build_dashboard_charts_js(
    cashflow: list[MonthlyCashFlow],
    primary_cats: list[CategorySpendSummary],
    sub_cats: list[CategorySpendSummary],
    selected_year: str = "",
) -> str:
    """Build the inline Chart.js initialization script for the overview dashboard.

    Args:
        cashflow: Monthly income vs. expense records (newest first).
        primary_cats: Expense totals rolled up by top-level Primary category.
        sub_cats: Expense totals broken down by full Primary/Subcategory path.
        selected_year: Active 4-digit year filter (empty string means All Years).

    Returns:
        HTML <script> block initializing the donut and bar charts with click handlers.
    """
    total_primary = sum(float(r.total_spent) for r in primary_cats)
    major_labels: list[str] = []
    major_values: list[float] = []
    other_total = 0.0

    for r in primary_cats:
        val = float(r.total_spent)
        pct = (val / total_primary * 100.0) if total_primary > 0 else 0.0
        if pct >= 3.0 or len(major_labels) < 5:
            major_labels.append(r.category_name)
            major_values.append(round(val, 2))
        else:
            other_total += val

    if other_total > 0:
        major_labels.append("Other (< 3%)")
        major_values.append(round(other_total, 2))

    donut_labels = json.dumps(major_labels)
    donut_values = json.dumps(major_values)

    chronological_cf = list(reversed(cashflow[:18]))
    cf_labels = json.dumps([r.year_month for r in chronological_cf])
    cf_income = json.dumps([float(r.income) for r in chronological_cf])
    cf_expense = json.dumps([float(r.expenses) for r in chronological_cf])

    top_subs = sub_cats[:8]
    sub_labels = json.dumps([r.category_name for r in top_subs])
    sub_values = json.dumps([float(r.total_spent) for r in top_subs])
    year_js = json.dumps(selected_year)

    pie_palette: tuple[str, ...] = (
    "#f55454",  # Coral Red
    "#6085eb",  # Periwinkle Blue
    "#80eb6a",  # Fresh Meadow Green
    "#f59343",  # Tangerine Orange
    "#ea6dee",  # Orchid Magenta
    "#77dce4",  # Bright Aqua Cyan
    "#f5f051",  # Sunny Lemon Yellow
    "#9c78f5",  # Soft Violet Indigo
    "#5ce6b4",  # Mint Seafoam
    "#f573a8",  # Bubblegum Rose
    "#c2eb5e",  # Crisp Lime
    "#f5b851",  # Warm Marigold
)
    income_color = ["#42a15d"]
    expense_color = ["#d1555d"]
    bar_color = ["#6085eb"]

    return f"""<script>
  const activeYear = {year_js};
  const yearSuffix = activeYear ? "&year=" + encodeURIComponent(activeYear) : "";
  const palette = {json.dumps(pie_palette)};

  const donutLabels = {donut_labels};
  new Chart(document.getElementById("donutChart"), {{
    type: "doughnut",
    data: {{
      labels: donutLabels,
      datasets: [{{ data: {donut_values}, backgroundColor: palette, borderWidth: 2 }}]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: false,
      plugins: {{ legend: {{ position: "right" }} }},
      onClick: (_, elements) => {{
        if (elements.length > 0) {{
          const cat = donutLabels[elements[0].index];
          if (cat === "Other (< 3%)") {{
            window.location.href = "/transactions" + (activeYear ? "?year=" + encodeURIComponent(activeYear) : "");
          }} else {{
            window.location.href = "/transactions?category=" + encodeURIComponent(cat) + yearSuffix;
          }}
        }}
      }}
    }}
  }});

  const cfLabels = {cf_labels};
  new Chart(document.getElementById("cashflowChart"), {{
    type: "bar",
    data: {{
      labels: cfLabels,
      datasets: [
        {{ label: "Income", data: {cf_income}, backgroundColor: {json.dumps(income_color)} }},
        {{ label: "Expenses", data: {cf_expense}, backgroundColor: {json.dumps(expense_color)} }}
      ]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: false,
      onClick: (_, elements) => {{
        if (elements.length > 0) {{
          const mo = cfLabels[elements[0].index];
          window.location.href = "/transactions?month=" + encodeURIComponent(mo);
        }}
      }}
    }}
  }});

  const subLabels = {sub_labels};
  new Chart(document.getElementById("subcatChart"), {{
    type: "bar",
    data: {{
      labels: subLabels,
      datasets: [{{ label: "Total Spent ($)", data: {sub_values}, backgroundColor: {json.dumps(bar_color)} }}]
    }},
    options: {{
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {{ legend: {{ display: false }} }},
      onClick: (_, elements) => {{
        if (elements.length > 0) {{
          const cat = subLabels[elements[0].index];
          window.location.href = "/transactions?category=" + encodeURIComponent(cat) + yearSuffix;
        }}
      }}
    }}
  }});
</script>"""
