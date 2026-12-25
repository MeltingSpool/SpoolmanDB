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


def _extract_weight(value: Any) -> int:
    """Extract weight value from a dict or direct value."""
    return value.get("weight", 1000) if isinstance(value, dict) else value


def _extract_base_name(name: str) -> str:
    """Extract base name from filament name by removing color keywords.

    Args:
        name: The filament name (may contain {color_name} placeholder)

    Returns:
        Base name without color (e.g., "{color_name}" or "Bio {color_name}")
    """
    if "{color_name}" in name:
        return name
    base = name
    for color in ["Black", "Blue", "Red", "Green", "White", "Yellow", "Grey"]:
        base = base.replace(color, "")
    return base.strip() or "{color_name}"


def _generate_filament_key(
    material: str,
    name: str,
    weights: list | None = None,
    diameters: list | None = None,
    tolerance: float | None = None,
    extruder_temp_range: list | None = None,
    bed_temp_range: list | None = None,
) -> tuple:
    """Generate a key for filament grouping based on material + base_name + weights.

    This key is used to group filaments that should be merged together.
    The key is (material, base_name, weights_tuple, diameters_tuple, tolerance) where:
    - material: material name (case preserved as-is)
    - base_name: the template name without color (e.g., "{color_name}" or "Bio {color_name}")
    - weights_tuple: sorted tuple of weights for grouping
    - diameters_tuple: sorted tuple of diameters (so different diameters prevent merging)
    - tolerance: tolerance value

    Note: temperatures are NOT included in the key because they should be preserved
    from existing data when merging with scraped data, not used to prevent merging.

    Args:
        material: The material name
        name: The filament name (may contain {color_name} placeholder)
        weights: Optional list of weight values for grouping
        diameters: Optional list of diameter values
        tolerance: Optional tolerance value
        extruder_temp_range: Optional extruder temperature range (ignored for grouping)
        bed_temp_range: Optional bed temperature range (ignored for grouping)

    Returns:
        Tuple of key components for grouping
    """
    base_name = _extract_base_name(name)
    parts = [material, base_name]
    if weights is not None:
        weights_tuple = tuple(sorted(_extract_weight(w) for w in weights))
        parts.append(weights_tuple)
    else:
        parts.append(())
    if diameters is not None:
        diameters_tuple = tuple(sorted(diameters))
        parts.append(diameters_tuple)
    else:
        parts.append(())
    parts.append(tolerance)
    return tuple(parts)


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
    4. Preserve hex values from existing colors; do NOT use scraped hex
    5. Preserve colors from existing that weren't scraped (no data loss)

    Args:
        scraped_colors: List of scraped color dictionaries
        existing_colors: List of existing color dictionaries

    Returns:
        Merged list of color dictionaries
    """
    # Create lookup for scraped colors by name
    scraped_by_name = {c.get("name", "").lower(): c for c in scraped_colors}

    # Result: start with all existing colors
    merged_colors = []

    for existing_color in existing_colors:
        color_name_lower = existing_color.get("name", "").lower()

        if color_name_lower in scraped_by_name:
            # Color exists in both - update with scraped data but preserve existing SKU
            scraped_color = scraped_by_name[color_name_lower]
            merged_color = existing_color.copy()

            # Preserve existing SKU - do NOT merge scraped SKUs
            if "sku" in existing_color:
                merged_color["sku"] = existing_color["sku"]

            # Preserve existing hex values - do NOT use scraped hex
            if "hex" in existing_color:
                merged_color["hex"] = existing_color["hex"]

            # Update other fields with scraped data (except SKU and hex)
            for key, value in scraped_color.items():
                if value is not None and key not in ("sku", "hex"):
                    merged_color[key] = value
            merged_colors.append(merged_color)
        else:
            # Color only exists in existing - keep it unchanged
            merged_colors.append(existing_color)

    return merged_colors


def merge_filament_data(scraped_entry: dict, existing_filament: dict) -> dict:
    """Merge scraped filament data with existing filament data.

    Rules:
    1. Update weights, diameters from scraped data
    2. Merge colors (preserve existing colors not scraped)
    3. Preserve SKU from existing data; scraped SKU only used as fallback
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
        "fill",
        "finish",
        "pattern",
        "translucent",
        "glow",
        "multi_color_direction",
    ]:
        scraped_value = scraped_entry.get(field)
        if scraped_value is not None:
            result[field] = scraped_value

    # Only add temperature/density fields from scraped if they exist AND result doesn't have them
    # and scraped value is not None
    for field in ["extruder_temp_range", "bed_temp_range", "extruder_temp", "bed_temp", "density"]:
        if field not in result and scraped_entry.get(field) is not None:
            result[field] = scraped_entry[field]

    # Update SKU if available (scraped SKU is used as a fallback if existing doesn't have one)
    if scraped_entry.get("sku") and "sku" not in result:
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

    # Create lookup for scraped entries using material + base name + weights + diameters
    # This allows grouping colors under the same base entry with same weights/diameters
    scraped_lookup = {}
    for entry in scraped_entries:
        name = entry.get("name", "")
        base_name = _extract_base_name(name)
        weights = tuple(sorted(_extract_weight(w) for w in entry.get("weights", [])))
        diameters = tuple(sorted(d for d in entry.get("diameters", [])))
        tolerance = entry.get("tolerance")
        key = _generate_filament_key(
            entry.get("material", ""), name, list(weights), list(diameters), tolerance, None, None
        )
        if key not in scraped_lookup:
            scraped_lookup[key] = []
        scraped_lookup[key].append(entry)

    # Combine scraped entries for each key
    combined_scraped_lookup = {}
    for key, entries in scraped_lookup.items():
        # Extract components from key: (material, base_name, weights_tuple, diameters_tuple, tolerance)
        material, base_name, weights_tuple, diameters_tuple, tolerance = key
        combined = {
            "name": entries[0].get("name", ""),
            "material": material,
            "weights": [{"weight": w, "spool_type": "plastic"} for w in weights_tuple],
            "diameters": list(diameters_tuple) if diameters_tuple else [],
            "colors": [],
            "tolerance": tolerance,
        }
        # Only add non-null temperature fields from scraped entries
        for entry in entries:
            for field in [
                "extruder_temp_range",
                "bed_temp_range",
                "extruder_temp",
                "bed_temp",
                "country_of_origin",
                "sds_url",
                "tds_url",
                "density",
                "fill",
                "finish",
                "pattern",
                "translucent",
                "glow",
                "multi_color_direction",
            ]:
                if entry.get(field) is not None:
                    combined[field] = entry[field]

            for d in entry.get("diameters", []):
                if d not in combined["diameters"]:
                    combined["diameters"].append(d)
            for c in entry.get("colors", []):
                if not any(
                    c.get("name", "").lower() == existing.get("name", "").lower() for existing in combined["colors"]
                ):
                    combined["colors"].append(c)
        combined_scraped_lookup[key] = combined

    # Group existing filaments by their key (material + base_name + weights + diameters)
    existing_groups = {}
    for filament in existing_filaments:
        name = filament.get("name", "")
        base_name = _extract_base_name(name)
        weights = tuple(sorted(_extract_weight(w) for w in filament.get("weights", [])))
        diameters = tuple(sorted(d for d in filament.get("diameters", [])))
        tolerance = filament.get("tolerance")
        key = _generate_filament_key(
            filament.get("material", ""), name, list(weights), list(diameters), tolerance, None, None
        )
        if key not in existing_groups:
            existing_groups[key] = []
        existing_groups[key].append(filament)

    updated_filaments = []
    processed_keys = set()

    # Process entries in the order they appear in existing filaments
    for filament in existing_filaments:
        name = filament.get("name", "")
        base_name = _extract_base_name(name)
        weights = tuple(sorted(_extract_weight(w) for w in filament.get("weights", [])))
        diameters = tuple(sorted(d for d in filament.get("diameters", [])))
        tolerance = filament.get("tolerance")
        key = _generate_filament_key(
            filament.get("material", ""), name, list(weights), list(diameters), tolerance, None, None
        )

        if key in processed_keys:
            # Skip - this entry was already combined with a previous entry
            continue

        if key in combined_scraped_lookup:
            # Found a match - combine all existing entries for this key
            combined_existing = existing_groups[key][0].copy()
            for other_filament in existing_groups[key][1:]:
                for color in other_filament.get("colors", []):
                    if not any(
                        color.get("name", "").lower() == c.get("name", "").lower() for c in combined_existing["colors"]
                    ):
                        combined_existing["colors"].append(color.copy())
                for weight in other_filament.get("weights", []):
                    if weight not in combined_existing["weights"]:
                        combined_existing["weights"].append(weight)
                for field in ["extruder_temp_range", "bed_temp_range", "extruder_temp", "bed_temp", "density"]:
                    if field not in combined_existing and other_filament.get(field) is not None:
                        combined_existing[field] = other_filament[field]
            # Merge scraped data
            merged = merge_filament_data(combined_scraped_lookup[key], combined_existing)
            # Preserve temperatures
            if combined_existing.get("extruder_temp_range") is not None:
                merged["extruder_temp_range"] = combined_existing["extruder_temp_range"]
            if combined_existing.get("bed_temp_range") is not None:
                merged["bed_temp_range"] = combined_existing["bed_temp_range"]
            updated_filaments.append(merged)
            processed_keys.add(key)
        else:
            # No match - keep original entry
            updated_filaments.append(filament)
            processed_keys.add(key)

    # Add any scraped entries that weren't matched to existing
    for key, combined_scraped in combined_scraped_lookup.items():
        if key not in processed_keys:
            updated_filaments.append(combined_scraped)

    return {"manufacturer": existing_data.get("manufacturer", "Unknown"), "filaments": updated_filaments}
