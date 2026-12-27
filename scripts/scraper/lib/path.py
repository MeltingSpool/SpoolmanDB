"""Path utilities for the scraper framework."""

from pathlib import Path

# Project root (SpoolmanDB directory)
# This file is in scripts/scraper/lib/, so four parents up is the project root.
ROOT = Path(__file__).resolve().parent.parent.parent.parent
SCRAPER_ROOT = ROOT / "scripts" / "scraper"

# Everything the scraper writes: its HTTP cache and its scraped output.
CACHE_DIR = ROOT / ".scrapers_cache"
