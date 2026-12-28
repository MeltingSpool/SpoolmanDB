# Bug Fix Plan

This document tracks the 15 bugs identified in the code review.

## Critical Issues

1. **update.py:91** - `_extract_weight` assumes input is always a dict; crashes on non-dict values
    - Fix: Added type check and default value handling, return float for precision
    - File: `scripts/scraper/lib/update.py`

2. **update.py:299** - Empty string values are skipped in `merge_filament_data`
    - Fix: Changed check from `is not None` to `not in (None, "")`
    - File: `scripts/scraper/lib/update.py`

3. **update.py:106** - Hardcoded English color names break translated color handling
    - Fix: Changed hardcoded colors to lowercase for case-insensitive matching
    - File: `scripts/scraper/lib/update.py`

4. **update.py:349** - Combined scraped entry missing required fields (sku, product_name, etc.)
    - Fix: Added proper handling for all fields including density
    - File: `scripts/scraper/lib/update.py`

5. **update.py:367** - Color deduplication may add duplicates
    - Fix: Added seen color names set to track colors added in the same iteration
    - File: `scripts/scraper/lib/update.py`

6. **update.py:402** - Shallow copy with potential mutable reference issues
    - Fix: Used `copy.deepcopy()` for nested structures like colors and weights
    - File: `scripts/scraper/lib/update.py` (added `import copy`)

7. **update.py:336** - Weight extraction fails on malformed data (wrong key names)
    - Fix: Added handling for non-dict values (int, float, and other types)
    - File: `scripts/scraper/lib/update.py`

8. **http_client.py:37** - Race condition in cache directory creation
    - Fix: Changed from `Path.mkdir()` to `os.makedirs()` with `exist_ok=True`
    - File: `scripts/scraper/lib/http_client.py` (added `import os`)

9. **run.py:1391** - `scraped_at` field never populated (stays null)
    - Fix: Set timestamp using `datetime.now(timezone.utc).isoformat()`
    - File: `scripts/scraper/run.py` (added import for datetime)

10. **\_1233d.py:1778** - Hex regex only matches 6-digit codes, missing 3-digit and 8-digit codes
    - Fix: Updated regex to match 3-digit, 6-digit, and 8-digit hex codes
    - File: `scripts/scraper/scrapers/_1233d.py`

11. **\_1233d.py:1581** - Class-level `_swatches` variable shared across instances
    - Fix: Moved `_swatches` from class variable to instance variable in `__init__`
    - File: `scripts/scraper/scrapers/_1233d.py`

12. **Base.py:92** - Type mismatch: weights can be float|str but code assumes numeric
    - Fix: Updated `_extract_weight` to return float instead of int
    - File: `scripts/scraper/lib/update.py`

## Design/Convention Issues

13. **update.py:412** - `density` missing from `CATALOG_PHYSICAL_FIELDS`
    - Note: This field was already present in the code (verified at line 56)

14. **update.py:360** - Temperature fields unconditionally overwritten
    - Fix: Added check `if field not in combined` before setting from scraped entry
    - File: `scripts/scraper/lib/update.py`

15. **run.py:314** - Fragile path calculation (pre-existing bug)
    - Fix: Used `SCRIPT_DIR = Path(__file__).resolve().parent` for more reliable path resolution
    - File: `scripts/scraper/run.py`
