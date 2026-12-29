# Bill Collector

A modular personal finance, utility bill, and cash-flow tracker built in Python and SQLite. It parses PDF utility and mortgage statements (with automatic OCR fallback for scanned documents), imports bank and credit card CSV exports, organizes spending into a two-level category hierarchy, automatically links outgoing payments to utility bills, and serves both a DOS-style interactive CLI menu and a multi-threaded local browser dashboard.

> [!NOTE]
> Designed for lightweight Linux environments without requiring heavy external web frameworks or database servers—built on Python's standard library (`sqlite3`, `http.server`) with `pymupdf` and `pytesseract` for PDF/OCR ingestion.

---

## Key Features

### Supported Parsers (`parsers/`)

| Source Type | Biller / Institution | Formats & Capabilities |
| :--- | :--- | :--- |
| **PDF Utility** | **SMUD** | Electricity, solar net metering, grid consumption & export meters |
| **PDF Utility** | **PG&E** | Natural gas & electric (legacy and modern layouts with 300-DPI OCR fallback) |
| **PDF Utility** | **CHWD** | Citrus Heights Water District (legacy and Xpress Bill Pay formats) |
| **PDF Mortgage** | **Guild Mortgage** | Monthly mortgage statements |
| **PDF Telecom** | **Xfinity** | Monthly internet/cable statements |
| **Bank CSV** | **Golden 1 Credit Union** | Checking & Savings exports with pre-tagged categories |
| **Card CSV** | **Citi Costco Visa** | Credit card exports with automatic debit/credit sign normalization |

### Core Capabilities

- [x] **Unified CLI & Interactive Menu (`main.py`):** Launch the interactive menu with `python main.py` or run direct subcommands (`import`, `web`, `dashboard`, `categorize`, `meters`, `dump-text`).
- [x] **SHA-256 Deduplication:** Prevents duplicate imports across overlapping statements while preserving legitimate identical same-day purchases.
- [x] **Automatic Bill Linking:** Matches outgoing ACH bank payments to imported utility and mortgage bills (`bill_id`).
- [x] **Two-Level Category Hierarchy (`db/categories.py`):** Supports `Primary` and `Primary/Subcategory` paths (preserving slashes inside sub-categories such as `Home/Mortgage/Rent`).
- [x] **Persistent Keyword Rules (`category_rules`):** Saves merchant keyword overrides that automatically categorize future CSV imports.
- [x] **Multi-Threaded Local Web UI (`web/`):** Built with `ThreadingHTTPServer`, SRI-pinned Chart.js visualizations, and click-to-drill-down filtering across three pages:
  - **Overview Dashboard (`/`):** Year selector, `Exclude Mortgage/Rent` toggle, KPI summary cards, and interactive donut/bar charts.
  - **Transactions & Categorizer (`/transactions`):** Multi-filter search, bulk checkbox recategorization, and persistent rule creation.
  - **Bills & Meters (`/bills`):** Multi-biller monthly trend chart with click-to-edit drill-down for bill dates, amounts, meter readings, and meter labels.

---

## Project Structure

~~~text
bill_collector/
├── main.py                     # Unified CLI entry point (interactive menu & subcommands)
├── importer.py                 # PDF bill ingestion pipeline with OCR fallback
├── tx_importer.py              # CSV transaction ingestion pipeline & bill auto-linker
├── categorizer.py              # Library & helpers for recategorizing & keyword rules
├── dashboard.py                # Terminal tables for utility usage & cash-flow analytics
├── label_meter.py              # Library & helpers for labeling and merging OCR-typo meters
├── web/
│   ├── __init__.py             # Package entry point exporting serve_web_ui
│   ├── server.py               # Multi-threaded HTTP server & request router
│   ├── charts.py               # Chart.js configuration, color palette & click handlers
│   ├── bills_queries.py        # SQL queries & inline update helpers for /bills
│   ├── dashboard_template.py   # Overview dashboard HTML template
│   ├── bills_template.py       # Bills & Meters HTML template
│   └── tx_template.py          # Transaction filter & bulk recategorizer HTML template
├── db/
│   ├── schemas/                # Sequential SQLite schema files (01_billers .. 08_category_rules)
│   ├── analytics.py            # Cash-flow, category rollup, YoY spend & meter usage queries
│   ├── categories.py           # Two-level category CRUD & alias mapping
│   └── transactions.py         # Transaction CRUD & hash deduplication queries
├── models/                     # Pure Python dataclasses (Biller, Account, Bill, Meter, Category, Transaction)
├── parsers/                    # Modular PDF & CSV parser implementations
└── tests/                      # Automated pytest suite (62 tests)
~~~
---

## Quick Start & Subcommand Reference

Run `python main.py --help` (or `python main.py <subcommand> --help`) at any time for full flag details.

### 1. Interactive Menu (Default)

~~~bash
python main.py
~~~

### 2. Batch Import PDFs & CSVs (`import`)

> [!TIP]
> Import PDF bills **before** bank/card CSVs so outgoing ACH payments automatically link to existing bills in `billing.db`.

~~~bash
python main.py import ./bills/smud ./bills/pge ./bills/chwd ./bills/guild ./bills/xfinity -r --report --csv ./bills/golden1 ./bills/citi_costco
~~~
#### Re-Linking Existing Unlinked Transactions

If you import PDF bills **after** importing bank/card CSVs, scan existing unlinked transactions (`bill_id IS NULL`) and link them to matching bills:

~~~bash
python main.py import --relink
~~~

### 3. Launch the Local Web UI (`web`)

Start the server on your host/VM:

~~~bash
python main.py web
~~~

If running on a remote VM, forward a local port over SSH from your desktop/laptop:

~~~bash
ssh -L 8080:127.0.0.1:8000 user@your-debian-vm-ip
~~~

Then open **`http://127.0.0.1:8080`** in your browser.

### 4. Terminal Dashboards (`dashboard`)

~~~bash
python main.py dashboard                         # Utility bills, YoY spending & meter unit costs
python main.py dashboard --biller SMUD           # Filter utility dashboard by biller
python main.py dashboard --cashflow --year 2025  # Monthly cash flow & category spending
~~~

### 5. Recategorize Transactions & Manage Categories (`categorize`)

~~~bash
python main.py categorize                                                     # List category tree
python main.py categorize --inspect "Utilities/Phone"                         # View transactions in category
python main.py categorize --keyword "GOOGLE *FI" --category "Utilities/Phone" # Bulk update + save rule
python main.py categorize --delete-category "Category/Unused"                 # Delete empty category
~~~

### 6. Manage Utility Meters (`meters`)

~~~bash
python main.py meters                                               # List all meters
python main.py meters --meter 1234567 --label "Solar Export"        # Label a meter
python main.py meters --merge-from BAD_NUM --merge-into GOOD_NUM    # Merge OCR-typo meter
~~~

### 7. Inspect Raw PDF Text (`dump-text`)

Extract and print the exact text (with automatic Tesseract OCR fallback) that the parsers see for any PDF bill:

~~~bash
python main.py dump-text "bills/path/to/bill.pdf"
~~~

---

## Testing & Security Maintenance

### Automated Test Suite

Run all 62 unit and parser tests against isolated temporary SQLite fixtures:

~~~bash
python -m pytest -v
~~~

### File Permissions & Dependency Auditing

> [!IMPORTANT]
> Never commit `billing.db` or your live `bills/` statement directory to version control. Ensure both remain listed in `.gitignore`.

Restrict local file permissions on Linux:

~~~bash
chmod 600 billing.db
chmod 700 bills
~~~

Run static security analysis and dependency vulnerability checks periodically:

~~~bash
bandit -r . -x ./.venv,./tests
pip-audit
~~~
