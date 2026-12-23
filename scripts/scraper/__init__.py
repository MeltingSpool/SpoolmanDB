"""Scraping framework for 3D printing filament data.

This framework provides tools to scrape filament data from manufacturer websites
and compare/update the local SpoolmanDB catalog.

Usage:
    python scripts/scraper/run.py <manufacturer> [options]

Examples:
    python scripts/scraper/run.py 123-3d
    python scripts/scraper/run.py 123-3d --compare
    python scripts/scraper/run.py 123-3d --update
"""

from pathlib import Path
from typing import Protocol, TypedDict, Any

# ROOT should point to the project root (SpoolmanDB directory)
# The script is in scripts/scraper/ so we need to go up 3 levels
# parent: scraper -> parent: scripts -> parent: project root
ROOT = Path(__file__).resolve().parent.parent.parent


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
