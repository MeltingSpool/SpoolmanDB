"""Scrapers package for manufacturer-specific scraping implementations.

This package provides the base classes and utility functions for all scrapers.
"""

from pathlib import Path
from typing import Protocol, TypedDict, Any

# ROOT should point to the project root (SpoolmanDB directory)
# The script is in scripts/scraper/scrapers/ so we need to go up 4 levels
# parent: scrapers -> parent: scraper -> parent: scripts -> parent: project root
ROOT = Path(__file__).resolve().parent.parent.parent.parent

# Import shared utilities from update.py
from scripts.scraper.lib.update import load_existing_data, save_filament_data, _get_filename_for_manufacturer  # noqa: F401


class FilamentEntry(TypedDict):
    """Represents a single filament entry from a manufacturer."""

    name: str
    material: str
    density: float
    weights: list[dict[str, float | str]]
    diameters: list[float]
    colors: list[dict[str, Any]]
    tolerance: float | None
    extruder_temp: int | None
    extruder_temp_range: list[int] | None
    bed_temp: int | None
    bed_temp_range: list[int] | None
    country_of_origin: str | None
    sds_url: str | None
    tds_url: str | None


class ScrapedProduct(TypedDict):
    """Represents a product scraped from a manufacturer's website."""

    product_name: str
    product_url: str
    material: str
    prices: dict[str, float]  # weight -> price
    available_weights: list[float]
    available_diameters: list[float]
    colors: list[dict[str, Any]]  # name, hex, sku, etc.
    stock_status: str  # "in_stock", "out_of_stock", "discontinued"
    manufacturer_sku: str | None


class BaseScraper(Protocol):
    """Interface for all scrapers."""

    manufacturer_name: str
    base_url: str

    def scrape_catalog(self) -> list[ScrapedProduct]:
        """Scrape all products from the manufacturer's website."""
        ...

    def scrape_product_details(self, product_url: str) -> ScrapedProduct:
        """Scrape detailed information for a single product."""
        ...

    def expand_to_filament_entries(
        self, products: list[ScrapedProduct], existing_filaments: list[dict] | None = None
    ) -> list[FilamentEntry]:
        """Convert scraped products to SpoolmanDB filament entries."""
        ...


def normalize_name(name: str) -> str:
    """Normalize a filament name for comparison."""
    import re
    import unidecode

    # Remove special characters, lowercase, remove extra spaces
    normalized = unidecode.unidecode(name)
    normalized = re.sub(r"[^a-z0-9\s\-]", "", normalized.lower())
    normalized = re.sub(r"\s+", " ", normalized.strip())
    return normalized


def match_filaments(scraped: list[ScrapedProduct], existing: list[dict]) -> dict[str, list[dict]]:
    """Match scraped products to existing filament entries.

    Returns a dict with keys:
        - 'matched': products that matched existing entries
        - 'new': products not found in existing data
        - 'missing': existing entries not found in scraped data
    """
    from scripts.scraper.lib.naming import normalize_name

    matched = []
    new = []
    existing_matched = set()

    for product in scraped:
        product_key = (
            normalize_name(product["product_name"]),
            product["material"].lower(),
        )

        product_match = None
        for idx, existing_entry in enumerate(existing):
            existing_name = existing_entry.get("name", "")
            existing_material = existing_entry.get("material", "").lower()

            if product_key == (normalize_name(existing_name), existing_material):
                product_match = idx
                break

        if product_match is not None:
            matched.append({"product": product, "existing_index": product_match})
            existing_matched.add(product_match)
        else:
            new.append(product)

    missing = [entry for idx, entry in enumerate(existing) if idx not in existing_matched]

    return {"matched": matched, "new": new, "missing": missing}
