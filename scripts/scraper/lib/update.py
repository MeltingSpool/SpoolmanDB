"""Update utilities for filament data.

This module provides functionality to:
- Update existing filaments with scraped data
- Add new filaments
- Preserve existing data that wasn't scraped (no deletions)
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Any
from unidecode import unidecode

# ROOT should point to the project root (SpoolmanDB directory)
# The script is in scripts/scraper/lib/ so we need to go up 4 levels
# parent: lib -> parent: scraper -> parent: scripts -> parent: project root
ROOT = Path(__file__).resolve().parent.parent.parent.parent


def _get_filename_for_manufacturer(manufacturer: str) -> str:
    """Get the filename stem for a manufacturer.

    Uses the same normalization as the validator:
    - Transliterate to ASCII
    - Remove non-alphanumeric characters
    - Convert to lowercase
    """
    return re.sub(r"[^a-z0-9]", "", unidecode((manufacturer or "").lower()))


def load_existing_data(manufacturer: str) -> dict:
    """Load existing filament data for a manufacturer from the filaments directory.

    Args:
        manufacturer: The manufacturer name

    Returns:
        Dictionary with manufacturer name and filaments list
    """
    filename = _get_filename_for_manufacturer(manufacturer)
    data_file = ROOT / "filaments" / f"{filename}.json"
    if data_file.exists():
        with data_file.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {"manufacturer": manufacturer, "filaments": []}


def save_filament_data(manufacturer: str, data: dict) -> None:
    """Save filament data to the filaments directory.

    Args:
        manufacturer: The manufacturer name
        data: The filament data dictionary to save
    """
    filename = _get_filename_for_manufacturer(manufacturer)
    data_file = ROOT / "filaments" / f"{filename}.json"

    # Write JSON with proper formatting
    with data_file.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")  # Ensure trailing newline

    # Run Prettier to format the file
    subprocess.run(
        ["npx", "--yes", "prettier@3.10.2", "--write", str(data_file)],
        check=True,
        capture_output=True,
        text=True,
    )


def merge_colors(scraped_colors: list[dict], existing_colors: list[dict]) -> list[dict]:
    """Merge scraped colors with existing colors, preserving existing data.

    Rules:
    1. If scraped color name matches existing color name, update the existing color
    2. If scraped color name is new, add it
    3. Preserve SKU from existing colors; do NOT merge scraped SKUs
    4. Preserve colors from existing that weren't scraped (no data loss)

    Args:
        scraped_colors: List of scraped color dictionaries
        existing_colors: List of existing color dictionaries

    Returns:
        Merged list of color dictionaries
    """
    # Create lookup for scraped colors
    scraped_lookup = {c.get("name", "").lower(): c for c in scraped_colors}

    # Result: start with all existing colors
    merged_colors = []

    for existing_color in existing_colors:
        color_name_lower = existing_color.get("name", "").lower()

        if color_name_lower in scraped_lookup:
            # Color exists in both - update with scraped data but preserve existing SKU
            scraped_color = scraped_lookup[color_name_lower]
            merged_color = existing_color.copy()

            # Preserve existing SKU - do NOT merge scraped SKUs
            if "sku" in existing_color:
                merged_color["sku"] = existing_color["sku"]

            # Update other fields with scraped data (except SKU)
            for key, value in scraped_color.items():
                if value is not None and key != "sku":
                    merged_color[key] = value
            merged_colors.append(merged_color)
        else:
            # Color only exists in existing - keep it unchanged
            merged_colors.append(existing_color)

    # Add any new colors from scraped data that weren't in existing
    for scraped_color in scraped_colors:
        color_name_lower = scraped_color.get("name", "").lower()
        if color_name_lower not in scraped_lookup:
            merged_colors.append(scraped_color)

    return merged_colors


def merge_filament_data(scraped_entry: dict, existing_filament: dict) -> dict:
    """Merge scraped filament data with existing filament data.

    Rules:
    1. Update weights, diameters from scraped data
    2. Merge colors (preserve existing colors not scraped)
    3. Update SKU, eans from scraped data
    4. Keep existing density, temperatures unless scraped has them
    5. Do NOT delete existing filaments/colors

    Args:
        scraped_entry: Scraped filament entry
        existing_filament: Existing filament entry

    Returns:
        Merged filament entry
    """
    result = existing_filament.copy()

    # Update weights from scraped data
    if scraped_entry.get("weights"):
        result["weights"] = scraped_entry["weights"]

    # Update diameters from scraped data
    if scraped_entry.get("diameters"):
        result["diameters"] = scraped_entry["diameters"]

    # Merge colors
    if scraped_entry.get("colors"):
        result["colors"] = merge_colors(scraped_entry["colors"], existing_filament.get("colors", []))

    # Update other fields from scraped data (only if scraped has non-null values)
    for field in [
        "tolerance",
        "extruder_temp",
        "extruder_temp_range",
        "bed_temp",
        "bed_temp_range",
        "country_of_origin",
        "sds_url",
        "tds_url",
    ]:
        scraped_value = scraped_entry.get(field)
        if scraped_value is not None:
            result[field] = scraped_value

    # Update SKU if available
    if scraped_entry.get("sku"):
        result["sku"] = scraped_entry["sku"]

    return result


def update_local_data(
    scraped_entries: list[dict],
    existing_data: dict,
) -> dict:
    """Update local filament data with scraped information.

    This function:
    1. Updates existing filaments with scraped data
    2. Adds new filaments from scraped data
    3. Preserves existing filaments/colors that weren't scraped
    4. Does NOT delete anything
    5. Deduplicates filaments with identical keys

    Args:
        scraped_entries: List of scraped filament entries
        existing_data: Existing filament data dictionary

    Returns:
        Updated filament data dictionary
    """
    existing_filaments = existing_data.get("filaments", [])

    # Create lookup for scraped entries
    scraped_lookup = {}
    for entry in scraped_entries:
        key = (entry.get("material", "").lower(), entry.get("name", ""))
        scraped_lookup[key] = entry

    updated_filaments = []
    seen_keys = set()  # Track keys that have been processed
    scraped_keys_seen = set()  # Track which scraped keys have been used

    for filament in existing_filaments:
        key = (filament.get("material", "").lower(), filament.get("name", ""))
        if key in scraped_lookup and key not in seen_keys:
            # First occurrence - merge with scraped data
            updated_filaments.append(merge_filament_data(scraped_lookup[key], filament))
            seen_keys.add(key)
            scraped_keys_seen.add(key)
        elif key not in scraped_lookup:
            # This existing filament doesn't exist in scraped data - keep it unchanged
            updated_filaments.append(filament)
        else:
            # Key is in scraped_lookup but already seen (duplicate in existing)
            # Keep the existing entry unchanged (don't delete it)
            updated_filaments.append(filament)

    # Add any scraped entries that weren't matched to existing filaments
    for entry in scraped_entries:
        key = (entry.get("material", "").lower(), entry.get("name", ""))
        if key not in scraped_keys_seen:
            updated_filaments.append(entry)

    return {"manufacturer": existing_data.get("manufacturer", "Unknown"), "filaments": updated_filaments}
