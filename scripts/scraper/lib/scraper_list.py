"""List of available scrapers, loaded dynamically from the scrapers directory."""

import importlib
import sys
from pathlib import Path


def get_available_scrapers() -> dict[str, type]:
    """Get a dictionary of available scrapers loaded from the scrapers directory.

    Returns:
        Dict mapping manufacturer names to scraper classes
    """
    scrapers_dir = Path(__file__).resolve().parent.parent / "scrapers"
    scrapers = {}

    # Skip this module itself and base files
    skip_files = {"__init__.py", "scraper_list.py"}

    for scraper_file in sorted(scrapers_dir.glob("_*.py")):
        if scraper_file.name in skip_files:
            continue

        # Import the module
        module_name = f"scripts.scraper.scrapers.{scraper_file.stem}"
        if module_name in sys.modules:
            module = sys.modules[module_name]
        else:
            try:
                module = importlib.import_module(module_name)
            except ImportError as e:
                print(f"Warning: Failed to import {scraper_file}: {e}")
                continue

        # Look for Scraper class in the module
        if hasattr(module, "Scraper"):
            scraper_class = module.Scraper
            if hasattr(scraper_class, "manufacturer_name"):
                scrapers[scraper_class.manufacturer_name] = scraper_class

    return scrapers


def get_scraper(manufacturer: str):
    """Get the scraper class for a manufacturer.

    Args:
        manufacturer: Name of the manufacturer (e.g., "123-3D")

    Returns:
        Scraper class or None if not found
    """
    scrapers = get_available_scrapers()
    return scrapers.get(manufacturer)


def list_scrapers() -> list[str]:
    """Get a list of available scraper manufacturer names.

    Returns:
        List of manufacturer names that have scrapers
    """
    return sorted(get_available_scrapers().keys())
