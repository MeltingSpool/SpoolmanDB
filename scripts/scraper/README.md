# Scraping Framework

A framework for scraping filament data from manufacturer websites and updating the SpoolmanDB catalog.

## Overview

The scraper framework provides:

1. **Infrastructure** - HTTP client with caching and rate limiting
2. **Base classes** - Standardized scraper interface
3. **Comparison utilities** - Compare scraped data with existing entries
4. **Update utilities** - Safely update filaments without deleting data
5. **Example scrapers** - Working scrapers that demonstrate the framework

## Architecture

```
scripts/scraper/
├── __init__.py              # Base classes (BaseScraper, ScrapedProduct, FilamentEntry)
├── run.py                   # Main entry point for running scrapers
├── lib/
│   ├── __init__.py          # Library utilities
│   ├── http_client.py       # HTTP client with caching/rate limiting
│   ├── naming.py            # Name normalization utilities
│   ├── compare.py           # Compare scraped vs existing data
│   ├── update.py            # Update filaments (no deletes)
│   └── scraper_list.py      # Dynamic scraper loading
└── scrapers/
    ├── __init__.py          # Shared utilities for scrapers
    ├── _1233d.py            # Example scraper for 123-3D
    └── _example.py          # Template for new scrapers
```

## Usage

### Basic Usage

```bash
# Run a scraper for a manufacturer
python scripts/scraper/run.py 123-3d

# Run in dry-run mode (no changes)
python scripts/scraper/run.py 123-3d --dry-run

# Show detailed output
python scripts/scraper/run.py 123-3d --verbose
```

### Create a New Scraper

1. Create a new file `scripts/scraper/scrapers/_yourmanufacturer.py`
2. Import base classes:

```python
from scripts.scraper import BaseScraper, ScrapedProduct, FilamentEntry
```

3. Implement the required methods:

```python
class YourManufacturerScraper(BaseScraper):
    manufacturer_name = "Your Manufacturer"
    base_url = "https://example.com"

    def scrape_catalog(self) -> list[ScrapedProduct]:
        # Scrape all products
        pass

    def scrape_product_details(self, product_url: str) -> ScrapedProduct:
        # Scrape details for a single product
        pass

    def expand_to_filament_entries(
        self, products: list[ScrapedProduct], existing_filaments: list[dict] | None = None
    ) -> list[FilamentEntry]:
        # Convert products to SpoolmanDB filament entries
        pass
```

4. Export the scraper:

```python
Scraper = YourManufacturerScraper
```

## Data Update Rules

The framework follows these rules for updating data:

1. **No Deletions** - Existing filaments/colors that aren't scraped are preserved
2. **Merge Colors** - Scraped colors are merged with existing colors
3. **Update SKUs** - New SKUs from scraping are added to existing entries
4. **Preserve Temperatures** - Existing temperature data is kept unless scraping provides it
5. **One SKU Per Entry** - SKUs are never merged; one SKU per filament-diameter-weight-color combination

## Example Scrape Output

```
Initializing scraper for 123-3d...
  - Manufacturer: 123-3D
  - Base URL: https://www.123-3d.co.uk

  - Found 45 existing entries

Scraping 123-3D...
  - Scraping catalog...
  - Found 50 products
  - Expanding to filament entries...
  - Generated 48 filament entries

SUMMARY
============================================================

Products scraped:       50
Filament entries:       48

Updated Data:
  - Total entries:        48
```

## Requirements

- Python 3.10+
- requests
- requests_cache
- beautifulsoup4
- unidecode
