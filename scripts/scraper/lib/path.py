"""Path utilities for the scraper framework."""

from pathlib import Path

# Project root (SpoolmanDB directory)
# Scripts are in scripts/scraper/ so parent.parent = scripts/
ROOT = Path(__file__).resolve().parent.parent
SCRAPER_ROOT = ROOT / "scripts" / "scraper"
