"""Scraper framework for updating SpoolmanDB filament data.

This package provides a framework for web scrapers that fetch filament data
from various manufacturers and update the SpoolmanDB catalog.

Usage:
    # List all available scrapers
    python scripts/scraper.py --list

    # Run a specific scraper (applies changes by default)
    python scripts/scraper.py 1233d

    # Dry run without applying changes
    python scripts/scraper.py 1233d --dry-run

    # Run multiple scrapers
    python scripts/scraper.py 1233d another_scraper
"""

import argparse
import importlib
import sys
from pathlib import Path

# Base path for scrapers
SCRAPERS_DIR = Path(__file__).resolve().parent


def discover_scrapers() -> dict:
    """Dynamically discover scrapers from files in the scrapers directory."""
    scrapers = {}
    for file_path in SCRAPERS_DIR.glob("[!_]*.py"):
        scraper_name = file_path.stem
        try:
            module = importlib.import_module(f"scripts.scrapers.{scraper_name}")
            if hasattr(module, "run"):
                scrapers[scraper_name] = module.run
        except Exception as e:
            print(f"Warning: Could not load scraper '{scraper_name}': {e}", file=sys.stderr)
    return scrapers


def run_scraper(name: str, dry_run: bool = False, scrapers: dict = None):
    """Run a specific scraper by name."""
    if scrapers is None:
        scrapers = discover_scrapers()
    scraper = scrapers.get(name)
    if not scraper:
        print(f"Error: Unknown scraper '{name}'", file=sys.stderr)
        print(f"Available scrapers: {', '.join(sorted(scrapers.keys()))}", file=sys.stderr)
        return 1
    return scraper(dry_run=dry_run)


def run_scrapers(names: list[str], dry_run: bool = False, scrapers: dict = None):
    """Run multiple scrapers."""
    if scrapers is None:
        scrapers = discover_scrapers()
    success = True
    for name in names:
        print(f"\n=== Running scraper: {name} ===", file=sys.stderr)
        try:
            result = run_scraper(name, dry_run=dry_run, scrapers=scrapers)
            if result != 0:
                success = False
                print(f"Scraper '{name}' failed with exit code {result}", file=sys.stderr)
        except Exception as e:
            success = False
            print(f"Scraper '{name}' raised exception: {e}", file=sys.stderr)
    return 0 if success else 1


def main():
    """Main entry point for the scraper framework."""
    parser = argparse.ArgumentParser(
        description="SpoolmanDB scraper framework",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    %(prog)s 1233d               Run the 123-3D scraper (applies changes)
    %(prog)s --list             List all available scrapers
    %(prog)s 1233d --dry-run    Dry run for 123-3D scraper
    %(prog)s 1233d another      Run multiple scrapers
        """,
    )
    parser.add_argument(
        "scraper", nargs="*", help="Name(s) of scraper(s) to run. If --list is used, lists all scrapers."
    )
    parser.add_argument("--list", action="store_true", help="List all available scrapers")
    parser.add_argument("--dry-run", action="store_true", help="Dry run (show changes without applying)")

    args = parser.parse_args()

    scrapers = discover_scrapers()

    if args.list:
        print("Available scrapers:")
        for name in sorted(scrapers.keys()):
            print(f"  {name}")
        return 0

    if args.scraper:
        return run_scrapers(args.scraper, dry_run=args.dry_run, scrapers=scrapers)

    parser.print_help()
    return 1
