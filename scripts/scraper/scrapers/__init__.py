"""Scrapers package for manufacturer-specific scraping implementations.

This package provides the base classes and utility functions for all scrapers.
"""

from pathlib import Path
from typing import Protocol, TypedDict, Any

from scripts.scraper.lib.path import ROOT  # noqa: F401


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
    fill: str | None
    finish: str | None
    pattern: str | None
    translucent: bool | None
    glow: bool | None
    multi_color_direction: str | None


class ScrapedVariant(TypedDict):
    """One purchasable colour/size combination of a scraped product."""

    color: str
    weight: float | None
    diameter: float | None
    sku: str | None


class ScrapedProduct(TypedDict, total=False):
    """Represents a product scraped from a manufacturer's website."""

    product_name: str
    product_url: str
    handle: str
    material: str
    product_line: str
    variants: list[ScrapedVariant]
    specs: dict[str, str]  # The manufacturer's own specification table
    available_weights: list[float]
    available_diameters: list[float]
    colors: list[dict[str, Any]]  # name, hex, sku, etc.
    stock_status: str  # "in_stock", "out_of_stock", "discontinued"
    manufacturer_sku: str | None
    extruder_temp_range: list[int] | None
    bed_temp_range: list[int] | None
    body_html: str  # Product description (for extracting temp ranges)


class BaseScraper(Protocol):
    """Interface for all scrapers."""

    manufacturer_name: str
    base_url: str

    def scrape_catalog(self) -> list[ScrapedProduct]:
        """Scrape all products from the manufacturer's website."""
        ...

    def expand_to_filament_entries(
        self, products: list[ScrapedProduct], existing_filaments: list[dict] | None = None
    ) -> list[FilamentEntry]:
        """Convert scraped products to SpoolmanDB filament entries."""
        ...


# Import shared utilities from lib modules
from scripts.scraper.lib.naming import normalize_name  # noqa: F401
from scripts.scraper.lib.update import (
    load_existing_data,
    save_filament_data,
    _get_filename_for_manufacturer,
)  # noqa: F401
