"""Interactive DOS-style menu and CLI entry point for the Bill Collector application."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

from categorizer import (
    inspect_category_transactions,
    list_all_categories,
    preview_matching_transactions,
    recategorize_by_ids,
    recategorize_by_keyword,
)
from dashboard import render_cashflow_dashboard, render_dashboard
from db import get_connection, init_db
from db.categories import delete_category
from importer import process_directories
from label_meter import list_all_meters, merge_meters, set_meter_label
from parsers import extract_pdf_text
from tx_importer import process_csv_paths
from web import serve_web_ui


def _menu_inspect_category(db_path: Path) -> None:
    """List categories and display transactions for a chosen category.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- INSPECT CATEGORY TRANSACTIONS ---")
    with closing(get_connection(db_path)) as conn:
        list_all_categories(conn)
        while True:
            query = _prompt_with_default(
                "Enter category name/keyword to inspect (or press Enter to return)"
            )
            if not query or query.lower() in {"q", "quit", "cancel", "back"}:
                break
            limit_str = _prompt_with_default("Max rows to display", "50")
            limit = int(limit_str) if limit_str.isdigit() else 50
            inspect_category_transactions(conn, query, limit=limit)


def _prompt_with_default(prompt: str, default: str = "") -> str:
    """Prompt the user for input and return default if left blank.

    Args:
        prompt: Text displayed to the user.
        default: Fallback value returned when the user presses Enter.

    Returns:
        Stripped user input or the default string.
    """
    suffix = f" [{default}]" if default else ""
    raw = input(f"{prompt}{suffix}: ").strip()
    return raw if raw else default


def _prompt_yes_no(prompt: str, default: bool = True) -> bool:
    """Prompt the user for a yes/no response.

    Args:
        prompt: Question text displayed to the user.
        default: Default boolean choice when the user presses Enter.

    Returns:
        True for yes, False for no.
    """
    hint = "Y/n" if default else "y/N"
    raw = input(f"{prompt} ({hint}): ").strip().lower()
    if not raw:
        return default
    return raw.startswith("y")


def _menu_import_bills(db_path: Path) -> None:
    """Handle interactive prompts for importing PDF bills from a directory.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- IMPORT PDF BILLS ---")
    dir_input = _prompt_with_default("Enter directory path(s) separated by spaces", "./bills")
    directories = [Path(p) for p in dir_input.split()]
    recursive = _prompt_yes_no("Scan subdirectories recursively?", default=True)
    show_report = _prompt_yes_no("Show detailed error report?", default=True)

    process_directories(
        directories,
        db_path,
        recursive=recursive,
        show_report=show_report,
    )


def _menu_import_csv(db_path: Path) -> None:
    """Handle interactive prompts for importing bank or credit card CSV files.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- IMPORT BANK / CREDIT CARD CSV ---")
    path_input = _prompt_with_default(
        "Enter CSV file or directory path(s)", "./bills/checking"
    )
    targets = [Path(p) for p in path_input.split()]
    process_csv_paths(targets, db_path)



def _menu_view_dashboard(db_path: Path) -> None:
    """Handle interactive filter prompts and render the spending/usage dashboard.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- SPENDING & USAGE DASHBOARD ---")
    year = _prompt_with_default("Filter by 4-digit year (leave blank for all)", "")
    biller = _prompt_with_default("Filter by biller name (leave blank for all)", "")
    limit_str = _prompt_with_default("Max recent rows to display", "12")
    limit = int(limit_str) if limit_str.isdigit() else 12

    render_dashboard(
        db_path,
        year_filter=year or None,
        biller_filter=biller or None,
        recent_limit=limit,
    )


def _menu_view_cashflow(db_path: Path) -> None:
    """Handle interactive filter prompts and render the cash-flow & category dashboard.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- BANK CASH FLOW & SPENDING CATEGORIES ---")
    year = _prompt_with_default("Filter by 4-digit year (leave blank for all)", "")
    category = _prompt_with_default(
        "Filter recent transactions by category (leave blank for all)", ""
    )
    limit_str = _prompt_with_default("Max recent transactions to display", "20")
    limit = int(limit_str) if limit_str.isdigit() else 20

    render_cashflow_dashboard(
        db_path,
        year_filter=year or None,
        category_filter=category or None,
        recent_limit=limit,
    )


def _menu_manage_meters(db_path: Path) -> None:
    """List registered meters and optionally assign or update a meter label.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- MANAGE METERS ---")
    with closing(get_connection(db_path)) as conn:
        list_all_meters(conn)
        if _prompt_yes_no("Would you like to assign or update a meter label?", default=False):
            meter_num = _prompt_with_default("Enter exact meter number")
            label = _prompt_with_default("Enter new label (e.g., 'Grid Consumption')")
            if meter_num and label:
                set_meter_label(conn, meter_num, label)


def _parse_row_selection(selection: str, max_index: int) -> list[int] | None:
    """Parse a user row selection string into 1-based indices.

    Supports 'all', comma-separated numbers, and hyphenated ranges (e.g., '1, 3, 5-8').

    Args:
        selection: Raw user input string.
        max_index: Maximum valid 1-based row number.

    Returns:
        Sorted list of selected 1-based indices, or None if invalid.
    """
    cleaned = selection.strip().lower()
    if cleaned == "all":
        return list(range(1, max_index + 1))

    chosen: set[int] = set()
    for part in cleaned.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            bounds = token.split("-", maxsplit=1)
            if not (bounds[0].strip().isdigit() and bounds[1].strip().isdigit()):
                return None
            start, end = int(bounds[0].strip()), int(bounds[1].strip())
            if start < 1 or end > max_index or start > end:
                return None
            chosen.update(range(start, end + 1))
        elif token.isdigit():
            num = int(token)
            if num < 1 or num > max_index:
                return None
            chosen.add(num)
        else:
            return None

    return sorted(chosen) if chosen else None

def _menu_recategorize(db_path: Path) -> None:
    """Interactive workflow to preview and recategorize all or selected transactions.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- RECATEGORIZE TRANSACTIONS ---")
    with closing(get_connection(db_path)) as conn:
        list_all_categories(conn)
        keyword = _prompt_with_default(
            "Enter keyword to match (or press Enter to cancel)"
        )
        if not keyword or keyword.lower() in {"q", "quit", "cancel"}:
            print("[INFO] Recategorization canceled.")
            return

        matches = preview_matching_transactions(conn, keyword)
        if not matches:
            print(f"[INFO] No transactions found matching '{keyword}'.")
            return

        print(f"\nFound {len(matches)} matching transaction(s):")
        for idx, row in enumerate(matches, start=1):
            print(
                f"  [{idx:>2}] {row['transaction_date']} | ${abs(row['amount']):>8,.2f} | "
                f"[{row['current_category']}] -> {row['description'][:46]}"
            )

        selection_raw = _prompt_with_default(
            "\nSelect rows to update ('all', e.g. '1, 3, 5-8', or Enter to cancel)"
        )
        if not selection_raw or selection_raw.lower() in {"q", "quit", "cancel"}:
            print("[INFO] Recategorization canceled.")
            return

        selected_indices = _parse_row_selection(selection_raw, len(matches))
        if selected_indices is None:
            print(f"[ERR] Invalid selection. Enter 'all' or numbers between 1 and {len(matches)}.")
            return

        new_cat = _prompt_with_default(
            "Enter new category name (or press Enter to cancel)"
        )
        if not new_cat or new_cat.lower() in {"q", "quit", "cancel"}:
            print("[INFO] Recategorization canceled.")
            return

        is_all = len(selected_indices) == len(matches)
        if not _prompt_yes_no(
            f"Update {len(selected_indices)} selected transaction(s) to '{new_cat}'?",
            default=False,
        ):
            print("[INFO] Recategorization canceled.")
            return

        if is_all:
            save_rule = _prompt_yes_no(
                "Save this keyword rule for future imports?", default=True
            )
            recategorize_by_keyword(conn, keyword, new_cat, save_rule=save_rule)
        else:
            selected_ids = [int(matches[i - 1]["id"]) for i in selected_indices]
            recategorize_by_ids(conn, selected_ids, new_cat)


def _menu_launch_web_ui(db_path: Path) -> None:
    """Prompt for host/port settings and start the local Web UI server.

    Args:
        db_path: Path to the SQLite database file.
    """
    print("\n--- LAUNCH LOCAL WEB UI ---")
    host = _prompt_with_default("Bind host (127.0.0.1 for local/SSH, 0.0.0.0 for LAN)", "127.0.0.1")
    port_str = _prompt_with_default("Port number", "8000")
    port = int(port_str) if port_str.isdigit() else 8000

    print("\nStarting server... Press Ctrl+C in this terminal to stop and return to the menu.")
    serve_web_ui(db_path, host=host, port=port)


def run_interactive_menu(db_path: Path) -> None:
    """Display the main DOS-style numbered menu loop until the user exits.

    Args:
        db_path: Path to the SQLite database file.
    """
    init_db(db_path)

    while True:
        print("\n" + "=" * 54)
        print("  BILL COLLECTOR - MAIN MENU")
        print(f"  Database: {db_path}")
        print("=" * 54)
        print("  [1] Import PDF Bills from Directory")
        print("  [2] Import Bank / Credit Card CSV")
        print("  [3] View Utility & Bill Dashboard")
        print("  [4] View Bank Cash Flow & Categories")
        print("  [5] Inspect Category Transactions")
        print("  [6] Recategorize Transactions")
        print("  [7] List / Label Utility Meters")
        print("  [8] Launch Local Web UI (Browser)")
        print("  [9] Exit")
        print("=" * 54)

        choice = input("Select an option [1-9]: ").strip()

        if choice == "1":
            _menu_import_bills(db_path)
        elif choice == "2":
            _menu_import_csv(db_path)
        elif choice == "3":
            _menu_view_dashboard(db_path)
        elif choice == "4":
            _menu_view_cashflow(db_path)
        elif choice == "5":
            _menu_inspect_category(db_path)
        elif choice == "6":
            _menu_recategorize(db_path)
        elif choice == "7":
            _menu_manage_meters(db_path)
        elif choice == "8":
            _menu_launch_web_ui(db_path)
        elif choice == "9":
            print("Exiting Bill Collector. Goodbye!")
            break
        else:
            print("[WARN] Invalid selection. Please enter a number from 1 to 9.")

        input("\nPress Enter to return to the Main Menu...")


def _cmd_import(args: argparse.Namespace) -> None:
    """Execute the 'import' subcommand for PDF bills and/or CSV transactions.

    Args:
        args: Parsed CLI namespace containing targets, csv paths, and report flags.
    """
    if args.targets:
        pdf_report = process_directories(
            args.targets, db_path=args.db, recursive=args.recursive
        )
        print(
            f"\nPDF Import Summary: {pdf_report.imported} imported, "
            f"{pdf_report.skipped_duplicate} duplicates skipped, "
            f"{pdf_report.failed} failed."
        )
        if args.report or args.report_file:
            summary_text = pdf_report.format_summary()
            if args.report:
                print("\n" + summary_text)
            if args.report_file:
                args.report_file.write_text(summary_text, encoding="utf-8")
                print(f"Report written to {args.report_file}")

    if args.csv:
        tx_report = process_csv_paths(args.csv, db_path=args.db)
        print(
            f"\nCSV Import Summary: {tx_report.imported} imported, "
            f"{tx_report.skipped_duplicate} duplicates skipped, "
            f"{tx_report.linked_bills} linked to bills."
        )

    if not args.targets and not args.csv:
        print("[WARN] No PDF paths or --csv paths provided to 'import'.")


def _cmd_web(args: argparse.Namespace) -> None:
    """Execute the 'web' subcommand to launch the local browser UI.

    Args:
        args: Parsed CLI namespace containing db, host, and port.
    """
    serve_web_ui(args.db, host=args.host, port=args.port)


def _cmd_dashboard(args: argparse.Namespace) -> None:
    """Execute the 'dashboard' subcommand for utility or cash-flow terminal views.

    Args:
        args: Parsed CLI namespace containing db, biller, cashflow, and year.
    """
    if args.cashflow:
        render_cashflow_dashboard(args.db, year_filter=args.year)
    else:
        render_dashboard(args.db, biller_filter=args.biller)



def _cmd_categorize(args: argparse.Namespace) -> None:
    """Execute the 'categorize' subcommand to list, inspect, or update categories.

    Args:
        args: Parsed CLI namespace containing category action arguments.
    """
    with closing(get_connection(args.db)) as conn:
        if args.delete_category:
            deleted = delete_category(conn, args.delete_category)
            if deleted:
                print(f"Deleted unused category: {args.delete_category}")
            else:
                print(
                    f"[WARN] Could not delete '{args.delete_category}' "
                    f"(not found or still in use)."
                )
        elif args.keyword and args.category:
            count = recategorize_by_keyword(
                conn,
                keyword=args.keyword,
                category_path=args.category,
                save_rule=not args.no_save_rule,
            )
            print(f"Updated {count} transaction(s) to '{args.category}'.")
        elif args.inspect:
            inspect_category_transactions(conn, args.inspect)
        else:
            list_all_categories(conn)


def _cmd_meters(args: argparse.Namespace) -> None:
    """Execute the 'meters' subcommand to list, label, or merge utility meters.

    Args:
        args: Parsed CLI namespace containing meter action arguments.
    """
    with closing(get_connection(args.db)) as conn:
        if args.merge_from and args.merge_into:
            moved = merge_meters(conn, args.merge_from, args.merge_into)
            print(
                f"Merged meter '{args.merge_from}' -> '{args.merge_into}' "
                f"({moved} reading(s) reassigned)."
            )
        elif args.meter and args.label is not None:
            updated = set_meter_label(conn, args.meter, args.label)
            if updated:
                print(f"Labeled meter '{args.meter}' as '{args.label}'.")
            else:
                print(f"[WARN] Meter '{args.meter}' not found.")
        else:
            list_all_meters(conn)


def _cmd_dump_text(args: argparse.Namespace) -> None:
    """Execute the 'dump-text' subcommand to print raw/OCR PDF text.

    Args:
        args: Parsed CLI namespace containing pdf_path.
    """
    if not args.pdf_path.is_file():
        print(f"[ERR] File not found: {args.pdf_path}")
        sys.exit(1)
    print(extract_pdf_text(args.pdf_path))


def main() -> None:
    """Parse CLI subcommands or launch the interactive menu if none is provided."""
    parser = argparse.ArgumentParser(
        prog="bill-collector",
        description="Personal finance, utility bill, and cash-flow tracker.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("billing.db"),
        help="Path to SQLite database file (default: billing.db).",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # 1. import subcommand
    import_parser = subparsers.add_parser(
        "import", help="Import PDF bills and/or bank/credit card CSV files."
    )
    import_parser.add_argument(
        "targets",
        nargs="*",
        type=Path,
        help="PDF files or directories to scan and import.",
    )
    import_parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Recursively scan subdirectories for PDFs.",
    )
    import_parser.add_argument(
        "--report",
        action="store_true",
        help="Print detailed import summary report to stdout.",
    )
    import_parser.add_argument(
        "--report-file",
        type=Path,
        default=None,
        help="Write detailed import summary report to a file.",
    )
    import_parser.add_argument(
        "--csv",
        nargs="+",
        type=Path,
        default=None,
        help="Bank or credit card CSV files/directories to import.",
    )
    import_parser.set_defaults(func=_cmd_import)

    # 2. web subcommand
    web_parser = subparsers.add_parser("web", help="Launch the local browser Web UI.")
    web_parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1).",
    )
    web_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="TCP port to listen on (default: 8000).",
    )
    web_parser.set_defaults(func=_cmd_web)

    # 3. dashboard subcommand
    dash_parser = subparsers.add_parser(
        "dashboard", help="Display utility or cash-flow terminal dashboards."
    )
    dash_parser.add_argument(
        "--biller",
        type=str,
        default=None,
        help="Filter utility dashboard by biller name (e.g., SMUD).",
    )
    dash_parser.add_argument(
        "--cashflow",
        action="store_true",
        help="Show monthly cash flow & category spending instead of utility bills.",
    )
    dash_parser.add_argument(
        "--year",
        type=str,
        default=None,
        help="Filter cash-flow dashboard by 4-digit year (e.g., 2025).",
    )
    dash_parser.set_defaults(func=_cmd_dashboard)

    # 4. categorize subcommand
    cat_parser = subparsers.add_parser(
        "categorize", help="List, inspect, or recategorize transactions & rules."
    )
    cat_parser.add_argument(
        "--inspect",
        type=str,
        default=None,
        help="Inspect transactions inside a category or primary category.",
    )
    cat_parser.add_argument(
        "--keyword",
        type=str,
        default=None,
        help="Case-insensitive substring to match transaction descriptions.",
    )
    cat_parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Target Primary or Primary/Subcategory path.",
    )
    cat_parser.add_argument(
        "--no-save-rule",
        action="store_true",
        help="Update matching rows without saving a persistent keyword rule.",
    )
    cat_parser.add_argument(
        "--delete-category",
        type=str,
        default=None,
        help="Delete an unused category by exact name.",
    )
    cat_parser.set_defaults(func=_cmd_categorize)

    # 5. meters subcommand
    meters_parser = subparsers.add_parser(
        "meters", help="List, label, or merge utility meters."
    )
    meters_parser.add_argument(
        "--meter",
        type=str,
        default=None,
        help="Meter number to label.",
    )
    meters_parser.add_argument(
        "--label",
        type=str,
        default=None,
        help="Friendly display label for --meter.",
    )
    meters_parser.add_argument(
        "--merge-from",
        type=str,
        default=None,
        help="Source meter number to merge from.",
    )
    meters_parser.add_argument(
        "--merge-into",
        type=str,
        default=None,
        help="Target meter number to merge into.",
    )
    meters_parser.set_defaults(func=_cmd_meters)

    # 6. dump-text subcommand
    dump_parser = subparsers.add_parser(
        "dump-text", help="Print raw extracted text (with OCR fallback) from a PDF."
    )
    dump_parser.add_argument(
        "pdf_path",
        type=Path,
        help="Path to the PDF file to inspect.",
    )
    dump_parser.set_defaults(func=_cmd_dump_text)

    args = parser.parse_args()
    if args.command is None:
        run_interactive_menu(args.db)
    else:
        args.func(args)


if __name__ == "__main__":
    main()
