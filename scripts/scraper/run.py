#!/usr/bin/env python3
"""Scraping framework runner.

This script orchestrates the scraping process for one or more manufacturers.

Usage:
    python scripts/scraper/run.py <manufacturer>... [options]

Examples:
    python scripts/scraper/run.py 123-3d
    python scripts/scraper/run.py 1233d
    python scripts/scraper/run.py 123-3d --dry-run
    python scripts/scraper/run.py 123-3d --verbose
    python scripts/scraper/run.py 1233d 3d4makers

Options:
    --dry-run       Run without saving any files or making changes
    --verbose       Show detailed output
    --compare       Show comparison report without scraping
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Add parent directory to path for imports
# For scripts/scraper/run.py: parent.parent.parent.parent = project root
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def slugify(manufacturer: str) -> str:
    """Convert a manufacturer name or slug to a standard slug format."""
    # Remove common separators and normalize
    return manufacturer.lower().strip().replace("-", "").replace(" ", "")


def get_scraper(manufacturer: str) -> Any:
    """Get the appropriate scraper for a manufacturer."""
    # Import here to allow the module to be loaded
    from scripts.scraper.lib.scraper_list import get_available_scrapers

    scrapers = get_available_scrapers()

    # Try exact match first
    for name, scraper_class in scrapers.items():
        if name.lower() == manufacturer.lower():
            return scraper_class()
        if slugify(name) == slugify(manufacturer):
            return scraper_class()

    raise ValueError(f"Unknown manufacturer: {manufacturer}. Available: {list(scrapers.keys())}")


def list_available_scrapers() -> list[str]:
    """Get a list of available scraper manufacturer names."""
    from scripts.scraper.lib.scraper_list import list_scrapers

    return list_scrapers()


def get_scraper_output_dir(manufacturer_slug: str) -> Path:
    """Get the output directory for a specific manufacturer.

    Scraped data is saved to .scrapers_cache/ for consistency with HTTP caching.
    """
    return ROOT / ".scrapers_cache" / manufacturer_slug


def run_scraper(scraper: Any, output_dir: Path, dry_run: bool = False) -> dict:
    """Run the scraper and return results.

    Args:
        scraper: Scraper instance
        output_dir: Directory to save outputs
        dry_run: If True, don't save files

    Returns:
        Results dictionary
    """
    print(f"Scraping {scraper.manufacturer_name}...")

    # Scrape the catalog
    print("  - Scraping catalog...")
    products = scraper.scrape_catalog()
    print(f"  - Found {len(products)} products")

    # Expand to filament entries
    print("  - Expanding to filament entries...")
    entries = scraper.expand_to_filament_entries(products)
    print(f"  - Generated {len(entries)} filament entries")

    # Save scraped data
    scraped_data_path = output_dir / "scraped_data.json"
    scraped_products_path = output_dir / "scraped_products.json"

    scraped_data = {
        "manufacturer": scraper.manufacturer_name,
        "scraped_at": None,  # Will be added if needed
        "filaments": entries,
    }

    scraped_products = {
        "manufacturer": scraper.manufacturer_name,
        "products": products,
    }

    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)

        # Save scraped data files
        for path, data in [
            (scraped_data_path, scraped_data),
            (scraped_products_path, scraped_products),
        ]:
            with path.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.write("\n")
                print(f"  - Saved {path.name} to {path}")

        # Run Prettier on scraped data files
        import subprocess

        subprocess.run(
            ["npx", "--yes", "prettier@3.10.2", "--write", str(scraped_data_path), str(scraped_products_path)],
            check=True,
            capture_output=True,
            text=True,
        )

    return {
        "products": products,
        "filament_entries": entries,
        "scraped_data": scraped_data,
        "scraped_products": scraped_products,
    }


def load_existing_data(scraper: Any) -> dict:
    """Load existing data for a manufacturer."""
    from scripts.scraper.lib.update import load_existing_data as load_data

    return load_data(scraper.manufacturer_name)


def update_local_data(scraper: Any, results: dict, dry_run: bool = False) -> dict:
    """Update local filament data with scraped information.

    Args:
        scraper: Scraper instance
        results: Results from run_scraper (contains 'products')
        dry_run: If True, don't save changes

    Returns:
        Updated data dictionary
    """
    print("Updating local data...")

    # Get the updated data using the framework's update function
    from scripts.scraper.lib.update import update_local_data

    updated_data = update_local_data(results["filament_entries"], load_existing_data(scraper))

    if dry_run:
        print("  - Dry run: not saving changes")
        print(f"  - Would update {len(updated_data['filaments'])} entries")
    else:
        # Save the updated data
        from scripts.scraper.lib.update import save_filament_data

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


def print_comparison_report(scraped: list, existing_data: dict) -> None:
    """Print a comparison report between scraped and existing data."""
    from scripts.scraper.lib.compare import generate_comparison_report, print_comparison_report

    report = generate_comparison_report(scraped, existing_data, include_details=False)
    print_comparison_report(report, verbose=False)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Run the scraping framework for one or more manufacturers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/scraper/run.py 123-3d
  python scripts/scraper/run.py 1233d
  python scripts/scraper/run.py 123-3d --dry-run
  python scripts/scraper/run.py 123-3d --verbose
  python scripts/scraper/run.py 1233d 3d4makers

Available scrapers:
  """ + "\n  ".join(list_available_scrapers()) if list_available_scrapers() else "None available",
    )
    parser.add_argument(
        "manufacturers",
        nargs="+",
        help="Manufacturer(s) to scrape (e.g., 123-3d, 3d4makers, or slugs like 1233d)",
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

    # Output directory is always project root / scraped_data
    output_dir = ROOT / "scraped_data"

    try:
        for manufacturer in args.manufacturers:
            print(f"Initializing scraper for {manufacturer}...")
            scraper = get_scraper(manufacturer)
            print(f"  - Manufacturer: {scraper.manufacturer_name}")
            print(f"  - Base URL: {scraper.base_url}")
            print()

            # Load existing data
            existing_data = load_existing_data(scraper)
            print(f"  - Found {len(existing_data.get('filaments', []))} existing entries")
            print()

            # Run the scraper
            results = run_scraper(scraper, get_scraper_output_dir(scraper.manufacturer_name), args.dry_run)
            print()

            # Update local data (default behavior unless --dry-run)
            if not args.dry_run:
                updated_data = update_local_data(scraper, results, dry_run=False)
            else:
                updated_data = None

            # Print summary
            print_summary(results, updated_data)
            print()

    except KeyboardInterrupt:
        print("\nScraping interrupted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        if args.verbose:
            import traceback

            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
