#!/usr/bin/env python3
"""Run scrapers using the framework.

Usage:
    # Run a specific scraper
    python scripts/scraper.py <scraper-name>

    # List all available scrapers
    python scripts/scraper.py --list

    # Dry run without applying changes
    python scripts/scraper.py <scraper-name> --dry-run
"""

import sys
from pathlib import Path

# Add parent directory to path for imports
SCRIPTS_DIR = Path(__file__).parent
if str(SCRIPTS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR.parent))

# Import scrapers module
import scripts.scrapers

if __name__ == "__main__":
    sys.exit(scripts.scrapers.main())
