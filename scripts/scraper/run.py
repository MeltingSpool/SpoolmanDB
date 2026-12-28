#!/usr/bin/env python3
"""Scraping framework runner.

This script orchestrates the scraping process for one or more manufacturers.

Usage:
    python scripts/scraper/run.py <manufacturer>... [options]

Options:
    --dry-run       Run without saving any files or making changes
    --verbose       Show detailed output
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Add parent directory to path for imports
# Compute ROOT relative to the script's location to ensure correctness
# when the script is run from any directory.
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent.parent
# Validate that ROOT exists and is the expected directory
if not ROOT.exists():
    raise RuntimeError(f"ROOT directory not found: {ROOT}")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.scraper.lib.format import run_prettier  # noqa: E402
from scripts.scraper.lib.scraper_list import get_scraper, list_scrapers  # noqa: E402
from scripts.scraper.lib.update import (  # noqa: E402
    load_existing_data,
    save_filament_data,
    update_local_data,
)


def get_scraper_output_dir(manufacturer_name: str) -> Path:
    """Get the output directory for a specific manufacturer.

    Scraped data is saved to .scrapers_cache/ for consistency with HTTP caching.
    The directory is spelled exactly as the scraper spells its own
    ``manufacturer_name``, so "123-3D" writes to .scrapers_cache/123-3D/.
    """
    return ROOT / ".scrapers_cache" / manufacturer_name


def run_scraper(scraper: Any, output_dir: Path, dry_run: bool = False) -> dict:
    """Run the scraper and return results.

    Progress is narrated through ``scraper.log``, so the runner does not carry
    its own idea of how loud to be: ``--verbose`` sets it once, on the scraper.

    Args:
        scraper: Scraper instance
        output_dir: Directory to save outputs
        dry_run: If True, don't save files

    Returns:
        Results dictionary
    """
    print(f"Scraping {scraper.manufacturer_name}...")

    # Scrape the catalog
    products = scraper.scrape_catalog()
    entries = scraper.expand_to_filament_entries(products)

    scraper.log(f"  - Found {len(products)} products")
    scraper.log(f"  - Generated {len(entries)} filament entries")

    # Save scraped data
    scraped_data_path = output_dir / "scraped_data.json"
    scraped_products_path = output_dir / "scraped_products.json"

    scraped_data = {
        "manufacturer": scraper.manufacturer_name,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "filaments": entries,
    }

    scraped_products = {
        "manufacturer": scraper.manufacturer_name,
        "products": products,
    }

    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)

        # Save scraped data files using save_filament_data
        for path, data in [
            (scraped_data_path, scraped_data),
            (scraped_products_path, scraped_products),
        ]:
            # Save without prettier in this function (run_prettier called below)
            with path.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.write("\n")
                print(f"  - Saved {path.name} to {path}")

        # Run Prettier on scraped data files
        run_prettier([str(scraped_data_path), str(scraped_products_path)])

    return {
        "products": products,
        "filament_entries": entries,
        "scraped_data": scraped_data,
        "scraped_products": scraped_products,
    }


def update_local_catalog(scraper: Any, results: dict, existing_data: dict, dry_run: bool = False) -> dict:
    """Update the catalog on disk with scraped information.

    This is the step that touches the filesystem: it loads the manufacturer's
    file, merges into it with ``lib.update.update_local_data``, and saves the
    result. The merge itself is a pure function and does no I/O.

    Args:
        scraper: Scraper instance
        results: Results from run_scraper (contains 'filament_entries')
        existing_data: Existing filament data (pre-loaded to avoid duplicate I/O)
        dry_run: If True, don't save changes

    Returns:
        Updated data dictionary
    """
    print("Updating local data...")

    updated_data = update_local_data(results["filament_entries"], existing_data)

    if dry_run:
        print("  - Dry run: not saving changes")
        print(f"  - Would update {len(updated_data['filaments'])} entries")
    else:
        save_filament_data(scraper.manufacturer_name, updated_data)
        print(f"  - Updated {len(updated_data['filaments'])} entries")

    return updated_data


def print_summary(results: dict, updated_data: dict | None) -> None:
    """Print a summary of the scraping results."""
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print()

    print(f"Products scraped:       {len(results['products'])}")
    print(f"Filament entries:       {len(results['filament_entries'])}")
    print()

    if updated_data:
        print("Updated Data:")
        print(f"  - Total entries:        {len(updated_data['filaments'])}")
        print()


def main():
    """Main entry point."""
    available = list_scrapers()
    available_list = "\n  ".join(available) if available else "None available"

    parser = argparse.ArgumentParser(
        description="Run the scraping framework for one or more manufacturers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Examples:
    python scripts/scraper/run.py 123-3d
    python scripts/scraper/run.py 123-3d --dry-run
    python scripts/scraper/run.py 123-3d --verbose

Available scrapers:
  {available_list}
""",
    )
    parser.add_argument(
        "manufacturers",
        nargs="+",
        help="Manufacturer(s) to scrape",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run without saving any files or making changes",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show detailed output",
    )

    args = parser.parse_args()

    failures: list[str] = []

    try:
        for manufacturer in args.manufacturers:
            # One manufacturer's failure is not a reason to abandon the rest of
            # the run, and its catalog has not been written by then, so the error
            # is reported here and the next manufacturer is tried.
            try:
                print(f"Initializing scraper for {manufacturer}...")
                scraper = get_scraper(manufacturer)(verbose=args.verbose)
                scraper.log(f"  - Manufacturer: {scraper.manufacturer_name}")
                scraper.log(f"  - Base URL: {scraper.base_url}")

                # Load existing data
                existing_data = load_existing_data(scraper.manufacturer_name)
                scraper.log(f"  - Found {len(existing_data.get('filaments', []))} existing entries")
                print()

                # Run the scraper
                results = run_scraper(scraper, get_scraper_output_dir(scraper.manufacturer_name), args.dry_run)
                print()

                # Update local data (default behavior unless --dry-run)
                if not args.dry_run:
                    updated_data = update_local_catalog(scraper, results, existing_data, dry_run=False)
                else:
                    updated_data = None

                # Print summary
                print_summary(results, updated_data)
            except Exception as e:
                failures.append(manufacturer)
                print(f"Error scraping {manufacturer}: {e}")
            print()
    except KeyboardInterrupt:
        print("\nScraping interrupted by user.")
        sys.exit(1)

    if failures:
        print(f"Failed: {', '.join(failures)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
