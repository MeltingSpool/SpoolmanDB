"""Scraping framework for 3D printing filament data.

This framework provides tools to scrape filament data from manufacturer websites
and update the local SpoolmanDB catalog.

Usage:
    python scripts/scraper/run.py <manufacturer> [options]

Examples:
    python scripts/scraper/run.py 123-3d
    python scripts/scraper/run.py 123-3d --dry-run
    python scripts/scraper/run.py 123-3d --verbose
"""

from pathlib import Path

# Import shared path constants
from scripts.scraper.lib.path import ROOT  # noqa: F401
