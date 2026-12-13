"""Interactive DOS-style menu and CLI entry point for the Bill Collector application."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

from dashboard import render_cashflow_dashboard, render_dashboard
from db import DEFAULT_DB_PATH, get_connection, init_db
from importer import process_directories
from label_meter import list_all_meters, set_meter_label
from tx_importer import process_csv_paths
from categorizer import (
    list_all_categories,
    preview_matching_transactions,
    recategorize_by_keyword,
)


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


def _menu_recategorize(db_path: Path) -> None:
    """Interactive workflow to preview and recategorize transactions by keyword.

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
        for row in matches[:12]:
            print(
                f"  {row['transaction_date']} | ${abs(row['amount']):,.2f} | "
                f"[{row['current_category']}] -> {row['description'][:50]}"
            )
        if len(matches) > 12:
            print(f"  ... and {len(matches) - 12} more.")

        new_cat = _prompt_with_default(
            "\nEnter new category name (or press Enter to cancel)"
        )
        if not new_cat or new_cat.lower() in {"q", "quit", "cancel"}:
            print("[INFO] Recategorization canceled.")
            return

        if not _prompt_yes_no(
            f"Update all {len(matches)} transaction(s) to '{new_cat}'?",
            default=False,
        ):
            print("[INFO] Recategorization canceled.")
            return

        save_rule = _prompt_yes_no(
            "Save this keyword rule for future imports?", default=True
        )
        recategorize_by_keyword(conn, keyword, new_cat, save_rule=save_rule)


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
        print("  [5] List / Label Utility Meters")
        print("  [6] Recategorize Transactions")
        print("  [7] Exit")
        print("=" * 54)

        choice = input("Select an option [1-7]: ").strip()

        if choice == "1":
            _menu_import_bills(db_path)
        elif choice == "2":
            _menu_import_csv(db_path)
        elif choice == "3":
            _menu_view_dashboard(db_path)
        elif choice == "4":
            _menu_view_cashflow(db_path)
        elif choice == "5":
            _menu_manage_meters(db_path)
        elif choice == "6":
            _menu_recategorize(db_path)
        elif choice == "7":
            print("Exiting Bill Collector. Goodbye!")
            break
        else:
            print("[WARN] Invalid selection. Please enter a number from 1 to 7.")

        input("\nPress Enter to return to the Main Menu...")


def main() -> None:
    """Launch the interactive menu by default, or run batch PDF/CSV imports from CLI."""
    parser = argparse.ArgumentParser(
        description="Bill Collector: Interactive utility bill & bank transaction manager."
    )
    parser.add_argument(
        "targets",
        nargs="*",
        type=Path,
        help="Optional PDF directories or .csv files to import directly from CLI.",
    )
    parser.add_argument(
        "--csv",
        nargs="+",
        type=Path,
        default=None,
        help="One or more bank/credit card .csv files or directories to import.",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Recursively scan subdirectories when running PDF batch import.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite database file (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print a detailed import report when running PDF batch import.",
    )
    parser.add_argument(
        "--report-file",
        type=Path,
        default=None,
        help="Optional file path to save the detailed PDF import report.",
    )
    args = parser.parse_args()

    if args.csv or args.targets:
        csv_targets: list[Path] = list(args.csv or [])
        pdf_dirs: list[Path] = []

        for target in args.targets:
            if target.suffix.lower() == ".csv":
                csv_targets.append(target)
            else:
                pdf_dirs.append(target)

        if pdf_dirs:
            process_directories(
                pdf_dirs,
                args.db,
                recursive=args.recursive,
                show_report=args.report,
                report_file=args.report_file,
            )
        if csv_targets:
            process_csv_paths(csv_targets, args.db)
    else:
        try:
            run_interactive_menu(args.db)
        except (KeyboardInterrupt, EOFError):
            print("\nExiting Bill Collector.")
            sys.exit(0)


if __name__ == "__main__":
    main()
