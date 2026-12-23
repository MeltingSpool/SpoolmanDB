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
    4. Keep existing density, temperatures (never overwrite with scraped data)
    5. Only include temperature fields if they have non-null values
    6. Do NOT delete existing filaments/colors

    Args:
        scraped_entry: Scraped filament entry
        existing_filament: Existing filament entry

    Returns:
        Merged filament entry
    """
    # Start with a copy of existing, but only include non-null values
    result = {}
    for key, value in existing_filament.items():
        if value is not None:
            result[key] = value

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
        "country_of_origin",
        "sds_url",
        "tds_url",
    ]:
        scraped_value = scraped_entry.get(field)
        if scraped_value is not None:
            result[field] = scraped_value

    # Only add temperature fields from scraped if they exist AND result doesn't have them
    # and scraped value is not None
    if "extruder_temp_range" not in result and scraped_entry.get("extruder_temp_range") is not None:
        result["extruder_temp_range"] = scraped_entry["extruder_temp_range"]
    if "bed_temp_range" not in result and scraped_entry.get("bed_temp_range") is not None:
        result["bed_temp_range"] = scraped_entry["bed_temp_range"]
    if "extruder_temp" not in result and scraped_entry.get("extruder_temp") is not None:
        result["extruder_temp"] = scraped_entry["extruder_temp"]
    if "bed_temp" not in result and scraped_entry.get("bed_temp") is not None:
        result["bed_temp"] = scraped_entry["bed_temp"]

    # Only add density from scraped if it exists AND result doesn't have it
    if "density" not in result and scraped_entry.get("density") is not None:
        result["density"] = scraped_entry["density"]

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

    # Create lookup for scraped entries using material + base name + weights
    # This allows grouping colors under the same base entry with same weights
    scraped_lookup = {}
    for entry in scraped_entries:
        name = entry.get("name", "")
        # Use the template name (e.g., "{color_name}" or "Bio {color_name}")
        if "{color_name}" in name:
            base_name = name
        else:
            # Extract base name by removing the color part
            base_name = (
                name.replace("Black", "")
                .replace("Blue", "")
                .replace("Red", "")
                .replace("Green", "")
                .replace("White", "")
                .replace("Yellow", "")
                .replace("Grey", "")
                .replace("Black", "")
                .strip()
            )
            base_name = base_name or "{color_name}"
        # Get sorted tuple of weights for grouping
        weights = tuple(sorted(w.get("weight", 1000) if isinstance(w, dict) else w for w in entry.get("weights", [])))
        key = (entry.get("material", "").lower(), base_name, weights)
        if key not in scraped_lookup:
            scraped_lookup[key] = []
        scraped_lookup[key].append(entry)

    # Combine scraped entries for each key
    combined_scraped_lookup = {}
    for key, entries in scraped_lookup.items():
        # Key is (material, base_name, weights_tuple)
        weights = key[2]  # Extract weights from the key
        combined = {
            "name": entries[0].get("name", ""),
            "material": entries[0].get("material"),
            "weights": [{"weight": w, "spool_type": "plastic"} for w in weights],
            "diameters": [],
            "colors": [],
            "tolerance": 0.05,
        }
        # Only add non-null temperature fields from scraped entries
        for entry in entries:
            if entry.get("extruder_temp_range") is not None:
                combined["extruder_temp_range"] = entry["extruder_temp_range"]
            if entry.get("bed_temp_range") is not None:
                combined["bed_temp_range"] = entry["bed_temp_range"]
            if entry.get("extruder_temp") is not None:
                combined["extruder_temp"] = entry["extruder_temp"]
            if entry.get("bed_temp") is not None:
                combined["bed_temp"] = entry["bed_temp"]
            if entry.get("country_of_origin") is not None:
                combined["country_of_origin"] = entry["country_of_origin"]
            if entry.get("sds_url") is not None:
                combined["sds_url"] = entry["sds_url"]
            if entry.get("tds_url") is not None:
                combined["tds_url"] = entry["tds_url"]
            if entry.get("density") is not None:
                combined["density"] = entry["density"]

            for d in entry.get("diameters", []):
                if d not in combined["diameters"]:
                    combined["diameters"].append(d)
            for c in entry.get("colors", []):
                if not any(
                    c.get("name", "").lower() == existing.get("name", "").lower() for existing in combined["colors"]
                ):
                    combined["colors"].append(c)
        combined_scraped_lookup[key] = combined

    # Group existing filaments by their key (material + base_name + weights)
    existing_groups = {}
    for filament in existing_filaments:
        name = filament.get("name", "")
        if "{color_name}" in name:
            base_name = name
        else:
            base_name = (
                name.replace("Black", "")
                .replace("Blue", "")
                .replace("Red", "")
                .replace("Green", "")
                .replace("White", "")
                .replace("Yellow", "")
                .replace("Grey", "")
                .replace("Black", "")
                .strip()
            )
            base_name = base_name or "{color_name}"
        # Get sorted tuple of weights
        weights = tuple(
            sorted(w.get("weight", 1000) if isinstance(w, dict) else w for w in filament.get("weights", []))
        )
        key = (filament.get("material", "").lower(), base_name, weights)
        if key not in existing_groups:
            existing_groups[key] = []
        existing_groups[key].append(filament)

    updated_filaments = []
    processed_keys = set()

    # Merge scraped data with existing filaments
    for key, combined_scraped in combined_scraped_lookup.items():
        if key in existing_groups:
            # Combine all existing filaments for this key into one entry
            combined_existing = existing_groups[key][0].copy()
            for filament in existing_groups[key][1:]:
                # Merge colors from other existing entries
                for filament_entry in existing_groups[key]:
                    for color in filament_entry.get("colors", []):
                        if not any(
                            color.get("name", "").lower() == c.get("name", "").lower()
                            for c in combined_existing["colors"]
                        ):
                            combined_existing["colors"].append(color.copy())
                # Merge weights from other existing entries
                for filament_entry in existing_groups[key]:
                    for weight in filament_entry.get("weights", []):
                        if weight not in combined_existing["weights"]:
                            combined_existing["weights"].append(weight)
                # Merge temperatures from other existing entries
                # For each field, use the first non-null value found
                for field in ["extruder_temp_range", "bed_temp_range", "extruder_temp", "bed_temp", "density"]:
                    val = combined_existing.get(field)
                    if val is None:
                        for filament_entry in existing_groups[key]:
                            val2 = filament_entry.get(field)
                            if val2 is not None:
                                combined_existing[field] = val2
                                break
                break  # Only process once
            # Merge scraped data into combined existing
            merged = merge_filament_data(combined_scraped, combined_existing)
            # Preserve temperatures from combined existing if they're non-null
            if combined_existing.get("extruder_temp_range") is not None:
                merged["extruder_temp_range"] = combined_existing["extruder_temp_range"]
            if combined_existing.get("bed_temp_range") is not None:
                merged["bed_temp_range"] = combined_existing["bed_temp_range"]
            updated_filaments.append(merged)
        else:
            # No existing filaments for this key - use combined scraped data
            updated_filaments.append(combined_scraped)

    # Add any existing filaments that weren't matched to scraped data
    for key, filaments in existing_groups.items():
        if key not in combined_scraped_lookup:
            for filament in filaments:
                updated_filaments.append(filament)

    return {"manufacturer": existing_data.get("manufacturer", "Unknown"), "filaments": updated_filaments}
