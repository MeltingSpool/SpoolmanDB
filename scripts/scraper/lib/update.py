"""Update utilities for filament data.

This module provides functionality to:
- Update existing filaments with scraped data
- Add new filaments
- Preserve existing data that wasn't scraped (no deletions)
"""

import json
from pathlib import Path
from typing import Any

# ROOT should point to the project root (SpoolmanDB directory)
# The script is in scripts/scraper/lib/ so we need to go up 4 levels
# parent: lib -> parent: scraper -> parent: scripts -> parent: project root
ROOT = Path(__file__).resolve().parent.parent.parent.parent


# Mapping for manufacturers where filename doesn't match the manufacturer name exactly
MANUFACTURER_FILENAME_MAP = {
    "1233d": "1233d",  # slug for 123-3D
    "123-3d": "1233d",
    "123-3d.co.uk": "1233d",
}


def _get_filename_for_manufacturer(manufacturer: str) -> str:
    """Get the filename stem for a manufacturer."""
    manufacturer_lower = manufacturer.lower().replace(" ", "")
    return MANUFACTURER_FILENAME_MAP.get(manufacturer_lower, manufacturer_lower)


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
    import subprocess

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
    3. Preserve SKU, eans, and other fields from existing colors if not overwritten
    4. Preserve colors from existing that weren't scraped (no data loss)

    Args:
        scraped_colors: List of scraped color dictionaries
        existing_colors: List of existing color dictionaries

    Returns:
        Merged list of color dictionaries
    """
    # Create lookup for existing colors
    existing_lookup = {c.get("name", "").lower(): c for c in existing_colors}

    # Create lookup for scraped colors
    scraped_lookup = {c.get("name", "").lower(): c for c in scraped_colors}

    # Result: start with all existing colors
    merged_colors = []

    for existing_color in existing_colors:
        color_name_lower = existing_color.get("name", "").lower()

        if color_name_lower in scraped_lookup:
            # Color exists in both - merge
            scraped_color = scraped_lookup[color_name_lower]
            merged_color = existing_color.copy()
            # Update with scraped data, but preserve existing-specific fields
            for key, value in scraped_color.items():
                if value is not None:  # Only update with non-null scraped values
                    merged_color[key] = value
            merged_colors.append(merged_color)
        else:
            # Color only exists in existing - keep it unchanged
            merged_colors.append(existing_color)

    # Add any new colors from scraped data that weren't in existing
    for scraped_color in scraped_colors:
        color_name_lower = scraped_color.get("name", "").lower()
        if color_name_lower not in existing_lookup:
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

    Args:
        scraped_entries: List of scraped filament entries
        existing_data: Existing filament data dictionary

    Returns:
        Updated filament data dictionary
    """
    existing_filaments = existing_data.get("filaments", [])

    # Create lookup for scraped entries by (material, name_pattern)
    scraped_lookup = {}
    for entry in scraped_entries:
        material = entry.get("material", "").lower()
        name_pattern = entry.get("name", "")
        key = (material, name_pattern)
        scraped_lookup[key] = entry

    # Create lookup for existing filaments by (material, name_pattern)
    existing_lookup = {}
    for filament in existing_filaments:
        material = filament.get("material", "").lower()
        name_pattern = filament.get("name", "")
        key = (material, name_pattern)
        existing_lookup[key] = filament

    # Build updated filaments list
    updated_filaments = []
    seen_keys = set()

    # Process existing filaments
    for filament in existing_filaments:
        material = filament.get("material", "").lower()
        name_pattern = filament.get("name", "")
        key = (material, name_pattern)

        if key in scraped_lookup:
            # Update with scraped data
            updated_filament = merge_filament_data(scraped_lookup[key], filament)
            updated_filaments.append(updated_filament)
        else:
            # Keep existing filament unchanged (no deletion)
            updated_filaments.append(filament)

        seen_keys.add(key)

    # Add any new filaments that don't exist locally
    for entry in scraped_entries:
        material = entry.get("material", "").lower()
        name_pattern = entry.get("name", "")
        key = (material, name_pattern)
        if key not in seen_keys:
            updated_filaments.append(entry)

    return {"manufacturer": existing_data.get("manufacturer", "Unknown"), "filaments": updated_filaments}
