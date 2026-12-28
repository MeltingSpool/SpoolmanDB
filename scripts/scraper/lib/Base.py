"""Shared types and the scraper interface.

This is the single home for the vocabulary every scraper speaks: the shape of a
filament entry, the shape of a product scraped from a manufacturer's website,
and the interface a scraper implements.

It imports nothing from the rest of the framework — not the HTTP client, not the
update helpers, not the scrapers themselves — so that nothing can cycle back
into it and a scraper can always import from here safely.
"""

import abc
from typing import Any, TypedDict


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
    sku: str | None  # SKU for the product (single value)
    extruder_temp_range: list[int] | None
    bed_temp_range: list[int] | None
    body_html: str  # Product description (for extracting temp ranges)


class BaseScraper(abc.ABC):
    """Interface for all scrapers.

    This is an abstract class rather than a protocol because scrapers inherit
    from it explicitly, and a subclass of a protocol inherits nothing: the
    methods below would become ordinary stubs returning ``...`` and a subclass
    could leave them unimplemented without anyone noticing. As an ABC they are
    the parts a subclass has to supply.
    """

    manufacturer_name: str
    base_url: str

    # Set by the runner before scraping. A subclass with its own ``__init__``
    # should accept this and pass it on to any session it opens.
    verbose: bool = False

    def log(self, message: str) -> None:
        """Print a progress line, but only when ``verbose`` is on.

        Detail a run produces a line per product belongs here rather than in a
        bare ``print``, so that a default run stays short without the detail
        having to be written twice.
        """
        if self.verbose:
            print(message)

    @abc.abstractmethod
    def scrape_catalog(self) -> list[ScrapedProduct]:
        """Scrape all products from the manufacturer's website."""
        ...

    @abc.abstractmethod
    def expand_to_filament_entries(
        self, products: list[ScrapedProduct], existing_filaments: list[dict] | None = None
    ) -> list[FilamentEntry]:
        """Convert scraped products to SpoolmanDB filament entries."""
        ...
