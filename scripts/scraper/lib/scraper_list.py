"""List of available scrapers, loaded dynamically from the scrapers directory."""

import importlib
import sys
from pathlib import Path

from scripts.scraper.lib.naming import slugify


def get_available_scrapers() -> dict[str, type]:
    """Get a dictionary of available scrapers loaded from the scrapers directory.

    Returns:
        Dict mapping manufacturer names to scraper classes
    """
    scrapers_dir = Path(__file__).resolve().parent.parent / "scrapers"
    scrapers = {}

    for scraper_file in sorted(scrapers_dir.glob("_*.py")):
        if scraper_file.name == "__init__.py":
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


def get_scraper(manufacturer: str) -> type:
    """Get the scraper class for a manufacturer.

    Matching is deliberately loose — case and punctuation are ignored — so that
    ``1233d``, ``123-3D`` and ``123 3d`` all reach the same scraper.

    Args:
        manufacturer: Name of the manufacturer, in any casing or punctuation

    Returns:
        The scraper class for that manufacturer

    Raises:
        ValueError: If no scraper matches the name
    """
    scrapers = get_available_scrapers()

    for name, scraper_class in scrapers.items():
        if name.lower() == manufacturer.lower() or slugify(name) == slugify(manufacturer):
            return scraper_class

    raise ValueError(f"Unknown manufacturer: {manufacturer}. Available: {list(scrapers.keys())}")


def list_scrapers() -> list[str]:
    """Get a list of available scraper manufacturer names.

    Returns:
        List of manufacturer names that have scrapers
    """
    return sorted(get_available_scrapers().keys())
