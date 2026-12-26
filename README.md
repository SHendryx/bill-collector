Bill Collector

A modular personal finance, utility bill, and cash-flow tracker built in Python and SQLite. It parses PDF utility and mortgage statements (with automatic OCR fallback for scanned documents), imports bank and credit card CSV exports, organizes spending into a two-level category hierarchy, automatically links outgoing payments to utility bills, and serves both a DOS-style interactive CLI menu and a local browser dashboard.

Features

• PDF Utility & Mortgage Parsers (parsers/):
	• Electricity, solar net metering, grid consumption & export meters
	• Natural gas & electric, including legacy and modern layouts with OCR fallback
	• Water District — legacy and Xpress Bill Pay formats)
	• Mortgage (Monthly mortgage statements)
	• Internet/cable statements
• Bank & Credit Card CSV Importers (parsers/ & tx_importer.py):
	• Checking & Savings exports with pre-tagged categories
	• Credit card exports with automatic debit/credit sign normalization
	• SHA-256 Deduplication: Prevents duplicate imports across overlapping statements while preserving legitimate identical same-day purchases.
	• Auto-Linking: Automatically matches outgoing ACH payments to imported utility/mortgage bills (bill_id).
• Two-Level Category Hierarchy (db/categories.py & categorizer.py):
	• Supports Primary and Primary/Subcategory paths (preserving slashes inside sub-categories such as Home/Mortgage/Rent).
	• Persistent merchant keyword override rules (category_rules) applied automatically on future imports.
• Interactive CLI & Local Web UI (main.py & web_ui.py):
	• Zero-dependency local HTTP server (http.server) with interactive Chart.js overview charts (/), click-to-drill-down filtering, and bulk checkbox recategorization (/transactions).

Project Structure

bill_collector/
├── main.py                     # Interactive CLI menu and batch import entry point
├── importer.py                 # PDF bill ingestion pipeline with OCR fallback
├── tx_importer.py              # CSV transaction ingestion pipeline & bill auto-linker
├── categorizer.py              # CLI & helper functions for recategorizing & keyword rules
├── dashboard.py                # Terminal tables for utility usage & cash-flow analytics
├── label_meter.py              # CLI utility for labeling and merging OCR-typo meters
├── web_ui.py                   # Local HTTP server for browser dashboard & categorizer
├── web_dashboard_template.py   # Overview dashboard HTML template
├── web_charts.py               # Chart.js configuration and click-to-drill-down handlers
├── web_templates.py            # Transaction filter & bulk recategorizer HTML template
├── db/
│   ├── schemas/                # Sequential SQLite schema files (01_billers .. 08_category_rules)
│   ├── analytics.py            # Cash-flow, category rollup, YoY spend & meter usage queries
│   ├── categories.py           # Two-level category CRUD & alias mapping
│   └── transactions.py         # Transaction CRUD & hash deduplication queries
├── models/                     # Pure Python dataclasses (Biller, Account, Bill, Meter, Category, Transaction)
├── parsers/                    # Modular PDF & CSV parser implementations
└── tests/                      # Automated pytest suite (60 tests)


Quick Start & Common Commands


1. Interactive Menu (Default)

python main.py
Use code with caution.

2. Batch Import PDFs & CSVs from CLI

Import PDFs first so outgoing bank transactions automatically link to existing bills:
python main.py ./bills/smud ./bills/pge ./bills/chwd ./bills/guild ./bills/xfinity -r --report --csv ./bills/golden1 ./bills/citi_costco
Use code with caution.

3. Launch the Local Web UI

Start the server on a Dev VM:
python main.py --web
Use code with caution.

Forward a local port over SSH from your desktop/laptop (using 8080 locally if 8000 is reserved):
ssh -L 8080:127.0.0.1:8000 user@your-dev-vm-ip
Use code with caution.
Open http://127.0.0.1:8080 in your browser.

4. Terminal Dashboards

python dashboard.py                        # Utility bills, YoY spending & meter unit costs
python dashboard.py --biller BILLER_NAME   # Filter utility dashboard by biller
python dashboard.py --cashflow --year 2025 # Monthly cash flow & category spending
Use code with caution.

5. Recategorize Transactions & Manage Categories (CLI)

python categorizer.py                                                    # List category tree
python categorizer.py --inspect "Utilities/Phone"                        # View transactions in category
python categorizer.py --keyword "GOOGLE *FI" --category "Utilities/Phone" # Bulk update + save rule
python categorizer.py --delete-category "Category/Unused"                # Delete empty category
Use code with caution.

6. Manage Utility Meters

python label_meter.py                                         # List all meters
python label_meter.py --meter 1234567 --label "Solar Export"  # Label a meter
python label_meter.py --merge-from BAD_NUM --merge-into GOOD_NUM # Merge OCR-typo meter
Use code with caution.

Testing & Security Maintenance

Run Automated Test Suite

python -m pytest -v
Use code with caution.

File Permissions & Auditing

Keep your SQLite database and raw statement folders restricted to your user account:
bash
chmod 600 billing.db
chmod 700 bills
Use code with caution.

Run static security and dependency checks periodically:
bandit -r . -x ./.venv,./tests
pip-audit
Use code with caution.