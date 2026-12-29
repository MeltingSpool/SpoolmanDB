"""Update utilities for filament data.

This module provides functionality to:
- Update existing filaments with scraped data
- Add new filaments
- Preserve existing data that wasn't scraped (no deletions)
"""

import copy
import json
import re
from pathlib import Path
from typing import Any

from unidecode import unidecode

from scripts.scraper.lib.format import run_prettier
from scripts.scraper.lib.materials import default_density
from scripts.scraper.lib.naming import normalize_for_matching
from scripts.scraper.lib.path import ROOT

# The fields the catalog and a scrape each know about. They are separate lists
# rather than one shared vocabulary because the order each field is written in
# is part of the output: the merged dictionary is serialized straight to the
# catalog, so reordering a field reorders the keys of every filament it touches.

# Every field a merge fills in from a scrape, and only where the catalog has
# nothing there yet. The catalog is preferred wherever the two disagree: a value
# a contributor researched is likelier to be right than the manufacturer's page,
# which can carry a mistake. The order is part of the output — the merged
# dictionary is serialized straight to the catalog — so it is kept as written.
SCRAPED_FILL_FIELDS: tuple[str, ...] = (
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
    "extruder_temp_range",
    "bed_temp_range",
    "extruder_temp",
    "bed_temp",
    "density",
)

# Every field a scrape can contribute to a combined entry, with the density
# sitting between the specification URLs and the editorial fields.
SCRAPED_COMBINED_FIELDS: tuple[str, ...] = (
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
)


def _get_filename_for_manufacturer(manufacturer: str) -> str:
    """Get the filename stem for a manufacturer.

    Uses the same normalization as the validator:
    - Transliterate to ASCII
    - Remove non-alphanumeric characters
    - Convert to lowercase
    """
    return re.sub(r"[^a-z0-9]", "", unidecode((manufacturer or "").lower()))


def _extract_base_name(name: str) -> str:
    """Extract base name from filament name by removing common color keywords.

    Args:
        name: The filament name (may contain {color_name} placeholder)

    Returns:
        Base name without color (e.g., "{color_name}" or "Bio {color_name}")
    """
    if "{color_name}" in name:
        return name
    # Use case-insensitive replacement for common color keywords
    base = name
    for color in ["black", "blue", "red", "green", "white", "yellow", "grey", "gray"]:
        base = base.replace(color.lower(), "")
    return base.strip() or "{color_name}"


def _generate_filament_key(
    material: str,
    name: str,
    weights: list | None = None,
    diameters: list | None = None,
) -> tuple:
    """Generate a key for filament grouping based on material + base_name + weights.

    This key is used to group filaments that should be merged together.
    The key is (material, base_name, weights_tuple, diameters_tuple) where:
    - material: material name (case preserved as-is)
    - base_name: the template name without color (e.g., "{color_name}" or "Bio {color_name}")
    - weights_tuple: sorted tuple of (weight, spool_type) pairs for grouping
    - diameters_tuple: sorted tuple of diameters (so different diameters prevent merging)

    Note: temperatures are NOT included in the key because they should be preserved
    from existing data when merging with scraped data, not used to prevent merging.

    The tolerance is not in the key either. A scrape that could not read a
    product's page has no tolerance to offer, and a key carrying one would read
    that as a different filament: the entry the catalog already holds would not
    match, and a second one would be appended beside it rather than merged into
    it. A tolerance is a property of the filament, not a part of its identity.

    The spool type is part of the key because a refill and a spool of the same
    weight are different products: the catalog records them as separate entries,
    and a merge that read them as one would fold the refill into the spool (or
    the other way around), losing the entry that was never mentioned.

    The components are unpacked positionally by ``update_local_data``, so their
    number and order are part of this function's contract.

    Args:
        material: The material name
        name: The filament name (may contain {color_name} placeholder)
        weights: Optional weight values for grouping
        diameters: Optional diameter values

    Returns:
        Tuple of key components for grouping
    """
    base_name = _extract_base_name(name)
    parts = [material, base_name]
    if weights is not None:
        weights_tuple = tuple(sorted((_extract_weight_with_spool(w) for w in weights), key=_weight_sort_key))
        parts.append(weights_tuple)
    else:
        parts.append(())
    if diameters is not None:
        diameters_tuple = tuple(sorted(diameters))
        parts.append(diameters_tuple)
    else:
        parts.append(())
    return tuple(parts)


def _weight_sort_key(weight_spool: tuple) -> tuple:
    """A sort key for (weight, spool_type) pairs that can hold a missing type.

    ``None`` does not compare with a string, so a weight whose spool type the
    catalog never recorded would raise rather than sort beside the ones that
    have one. Reading the missing type as the empty string gives every pair a
    place in the order without making two different spool types agree.
    """
    weight, spool_type = weight_spool
    return (weight, spool_type or "")


def _extract_weight_with_spool(value: Any) -> tuple:
    """Extract (weight, spool_type) from a dict or direct value.

    Returns a tuple to pair the weight with its spool type for the key.
    """
    if isinstance(value, dict):
        return (float(value.get("weight", 1000)), value.get("spool_type"))
    elif isinstance(value, (int, float)):
        return (float(value), None)
    else:
        return (1000.0, None)


def _filament_key(filament: dict) -> tuple:
    """The grouping key of one catalog or scraped entry.

    Every part of the merge reads the key the same way, and a part that read it
    differently would fail to match the entries the others found.
    """
    return _generate_filament_key(
        filament.get("material", ""),
        filament.get("name", ""),
        filament.get("weights", []),
        filament.get("diameters", []),
    )


def _covering_key(key: tuple, existing_keys: set[tuple]) -> tuple | None:
    """The catalog entry a scrape of fewer sizes belongs to, when one does.

    A catalog entry can list several weights and diameters where a scraper
    emits one entry per size. The two are the same filament, and without this
    the scrape would be appended beside the entry that already covers it.

    Two entries can cover the same size, and folding a scrape into the wrong
    one is worse than leaving it appended, so the guess is only made where a
    single entry covers it. A scrape that names no size at all is left to be
    appended: there is nothing to match on, and its colors could belong to any
    of the entries.
    """
    material, base_name, weights, diameters = key
    if not weights and not diameters:
        return None

    covers = {
        other
        for other in existing_keys
        if (other[0], other[1]) == (material, base_name)
        and set(weights) <= set(other[2])
        and set(diameters) <= set(other[3])
    }
    return covers.pop() if len(covers) == 1 else None


def _filament_path(manufacturer: str) -> Path:
    """The catalog file for a manufacturer, found however its name is cased.

    The stem is lower-cased, because that is how the validator compares it, but
    the file on disk is not: ``AzureFilm.json``, ``AmazonBasics.json`` and
    ``Numakers.json`` would each get a second, lower-case file beside them on a
    case-sensitive filesystem, and the catalog would end up holding the same
    manufacturer twice under two names.

    The directory is therefore read rather than probed. Testing a lower-cased
    path for existence cannot tell the two apart on a filesystem that ignores
    case, so it would pass on a Mac and break in CI.
    """
    stem = _get_filename_for_manufacturer(manufacturer)
    directory = ROOT / "filaments"
    for path in sorted(directory.glob("*.json")):
        if path.stem.lower() == stem:
            return path
    return directory / f"{stem}.json"


def load_existing_data(manufacturer: str) -> dict:
    """Load existing filament data for a manufacturer from the filaments directory.

    Args:
        manufacturer: The manufacturer name

    Returns:
        Dictionary with manufacturer name and filaments list
    """
    data_file = _filament_path(manufacturer)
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
    data_file = _filament_path(manufacturer)

    # Write JSON with proper formatting
    with data_file.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")  # Ensure trailing newline

    # Run Prettier to format the file
    run_prettier(data_file)


def _warn_no_swatch(color: dict) -> None:
    """Report a scraped color that cannot be written: the schema needs a hex."""
    print(f"  Warning: skipped color {color.get('name', '?')!r} - the manufacturer publishes no swatch")


def merge_colors(scraped_colors: list[dict], existing_colors: list[dict]) -> list[dict]:
    """Merge scraped colors with existing colors, preserving existing data.

    Where the two disagree the catalog wins: a color a contributor researched is
    likelier to be right than the manufacturer's page, so the name, SKU and
    swatch an existing color already has are kept and a scrape only fills in
    what is missing.

    Rules:
    1. A scraped color matching an existing one fills in the fields the catalog
       leaves blank
    2. A scraped color the catalog does not have is added, but only when the
       manufacturer published a swatch for it
    3. Existing colors the scrape did not find are kept
    4. A color that cannot be added is reported rather than dropped in silence

    A color is the same color whether it is matched by name or by SKU. The SKU
    is checked as well because a name is what a contributor chose and what the
    manufacturer publishes can differ: a color the catalog renamed would
    otherwise be added beside itself as a second color.

    Args:
        scraped_colors: List of scraped color dictionaries
        existing_colors: List of existing color dictionaries

    Returns:
        Merged list of color dictionaries
    """
    # Names are matched ignoring punctuation and spacing, so that a color the
    # manufacturer spells "Yellow green" is recognised as the catalog's
    # "Yellow/Green" instead of being added beside it as a second color. The
    # indexes hold positions rather than colors so that a color the scrape found
    # is not also appended as new.
    scraped_by_name = {normalize_for_matching(c.get("name", "")): i for i, c in enumerate(scraped_colors)}
    scraped_by_sku: dict[str, int] = {}
    for index, scraped_color in enumerate(scraped_colors):
        for sku in scraped_color.get("sku") or []:
            scraped_by_sku.setdefault(str(sku), index)

    merged_colors = []
    found: set[int] = set()

    for existing_color in existing_colors:
        index = scraped_by_name.get(normalize_for_matching(existing_color.get("name", "")))
        if index is None:
            index = next(
                (scraped_by_sku[str(sku)] for sku in existing_color.get("sku") or [] if str(sku) in scraped_by_sku),
                None,
            )

        if index is None:
            # Color only exists in existing - keep it unchanged. The copy keeps
            # the caller's own dictionary out of the result, so that editing the
            # merged colors cannot reach back into what was passed in.
            merged_colors.append(copy.deepcopy(existing_color))
            continue

        found.add(index)
        scraped_color = scraped_colors[index]

        # Color exists in both. The catalog's own value wins wherever it has one,
        # and everything else the scrape found is filled in around it: a color a
        # contributor researched is likelier to be right than the manufacturer's
        # page, which can carry a mistake. A SKU the catalog does not have is
        # therefore worth taking, and one it does have is left alone.
        merged_color = copy.deepcopy(existing_color)
        for field, value in scraped_color.items():
            if existing_color.get(field) not in (None, ""):
                continue
            if value is None or value == "":
                continue
            merged_color[field] = value
        merged_colors.append(merged_color)

    # A color the catalog does not have at all is new. It is only added when the
    # manufacturer published a swatch: the schema requires a hex on every color,
    # so one without it would make the catalog invalid rather than richer.
    for index, scraped_color in enumerate(scraped_colors):
        if index in found:
            continue
        if scraped_color.get("hex"):
            merged_colors.append(copy.deepcopy(scraped_color))
        else:
            _warn_no_swatch(scraped_color)

    return merged_colors


def merge_filament_data(scraped_entry: dict, existing_filament: dict) -> dict:
    """Merge scraped filament data with existing filament data.

    Rules:
    1. Update weights, diameters from scraped data
    2. Merge colors (the catalog's name, SKU and swatch win; see merge_colors)
    3. Fill in everything else only where the catalog has nothing yet
    4. Do NOT delete existing filaments/colors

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

    # Update weights from scraped data (merge instead of replace to preserve catalog weights)
    if scraped_entry.get("weights"):
        # Copied before anything is appended to it: the lists below are the
        # caller's own otherwise, and a merge that edits what it was given is a
        # merge that corrupts the catalog it is meant to be updating.
        existing_weights = copy.deepcopy(result.get("weights", []))
        # Create a set of existing weight values
        existing_weight_values = {w.get("weight") for w in existing_weights if isinstance(w, dict)}
        # Add scraped weights that aren't already present
        for scraped_weight in scraped_entry["weights"]:
            weight_val = scraped_weight.get("weight") if isinstance(scraped_weight, dict) else scraped_weight
            if weight_val not in existing_weight_values:
                existing_weights.append(copy.deepcopy(scraped_weight))
        result["weights"] = existing_weights

    # Update diameters from scraped data (merge instead of replace to preserve catalog diameters)
    if scraped_entry.get("diameters"):
        existing_diameters = copy.deepcopy(result.get("diameters", []))
        existing_diameter_set = set(existing_diameters)
        for d in scraped_entry["diameters"]:
            if d not in existing_diameter_set:
                existing_diameters.append(d)
        result["diameters"] = existing_diameters

    # Merge colors
    if scraped_entry.get("colors"):
        result["colors"] = merge_colors(scraped_entry["colors"], existing_filament.get("colors", []))

    # Everything else is filled in only where the catalog leaves it blank
    for field in SCRAPED_FILL_FIELDS:
        if field not in result and scraped_entry.get(field) not in (None, ""):
            result[field] = scraped_entry[field]

    # Update SKU if available (scraped SKU is used as a fallback if existing doesn't have one)
    if scraped_entry.get("sku") and "sku" not in result:
        result["sku"] = scraped_entry["sku"]

    return result


def _combine_scraped_entries(entries: list[dict], key: tuple) -> dict | None:
    """Combine scraped entries that share a key into the shape a merge writes.

    The weights and diameters come from the key — the sizes the entry is being
    combined for — and the spool type with each weight, so a refill is never
    written as a spool. Everything else is read off the entries: the tolerance
    and the physical properties are taken from the first entry that publishes
    them, and the colors are gathered from all of them.

    Returns ``None`` when nothing here could be written: no color has a swatch,
    or the material has no density anywhere. The caller reports the skip and
    leaves the catalog alone.
    """
    material, base_name, weights_tuple, diameters_tuple = key
    combined = {
        "name": entries[0].get("name", ""),
        "material": material,
        "weights": [{"weight": w, "spool_type": st} if st else {"weight": w} for (w, st) in weights_tuple],
        "diameters": list(diameters_tuple),
        "colors": [],
    }
    # The tolerance is read off the entries rather than carried in the key,
    # so that a scrape with none still matches the catalog entry that has
    # one. It is written only where there is a value: the schema takes a
    # number, and a null would make the catalog invalid.
    tolerance = next((e.get("tolerance") for e in entries if e.get("tolerance") is not None), None)
    if tolerance is not None:
        combined["tolerance"] = tolerance
    # Only add non-null temperature fields from scraped entries if not already set
    for entry in entries:
        for field in SCRAPED_COMBINED_FIELDS:
            if field not in combined and entry.get(field) not in (None, ""):
                combined[field] = entry[field]

        for d in entry.get("diameters", []):
            if d not in combined["diameters"]:
                combined["diameters"].append(d)
        # Track color names already added in this iteration to avoid duplicates from same entry
        seen_color_names = {c.get("name", "").lower() for c in combined["colors"] if c.get("name")}
        for c in entry.get("colors", []):
            color_name = (c.get("name") or "").lower()
            if not color_name or color_name in seen_color_names:
                continue
            if not c.get("hex"):
                # A color with no swatch cannot be written, whatever the
                # filament is: the schema requires a hex. merge_colors says
                # the same of a filament the catalog already has, and a new
                # one needs saying it of too.
                _warn_no_swatch(c)
                continue
            seen_color_names.add(color_name)
            combined["colors"].append(c)
    if not combined["colors"]:
        # Nothing here could be written: the catalog takes at least one
        # color, and a color without a swatch is not one it can hold.
        print(f"  Warning: skipped {material} {base_name} - none of its colors has a swatch")
        return None
    # A density the manufacturer does not publish comes from the material's
    # default, as CONTRIBUTING.md allows, so one that no scrape found is
    # filled from materials.json rather than written without it: the schema
    # requires a density, and an entry without one is not a catalog entry.
    if "density" not in combined:
        density = default_density(material)
        if density is None:
            print(
                f"  Warning: skipped {material} {base_name} - "
                "neither the manufacturer nor materials.json publishes a density"
            )
            return None
        combined["density"] = density
    return combined


def _sizes_of(entry: dict) -> set[tuple]:
    """The (weight, diameter) sizes an entry is sold in.

    The weight is its value alone: the spool type tells apart the entries that
    share a weight and has already done so by the time a scrape reaches here,
    so it is not part of a size.
    """
    return {
        (w.get("weight") if isinstance(w, dict) else w, d)
        for w in entry.get("weights", [])
        for d in entry.get("diameters", [])
    }


def _publishes(entry: dict, color: dict) -> bool:
    """Whether an entry publishes a colour, matched by name or by SKU.

    The same rule ``merge_colors`` matches on, so a colour the catalog renamed
    is recognised as the one the scrape published rather than read as new.
    """
    name = normalize_for_matching(color.get("name", ""))
    skus = {str(s) for s in color.get("sku") or []}
    for published in entry.get("colors", []):
        if normalize_for_matching(published.get("name", "")) == name:
            return True
        if skus and any(str(s) in skus for s in published.get("sku") or []):
            return True
    return False


def _drop_unconfirmed_colors(combined: dict, target: dict, scraped_for: list[dict]) -> dict:
    """Drop the new colours the scrape did not confirm at every size of the entry.

    CONTRIBUTING.md only allows grouping when every combination is actually
    sold: an entry that lists two sizes asserts that both are sold. A colour
    the scrape published at only one of them would add the other as a variant
    nobody confirmed, so it is left out and reported. A colour the catalog
    already has is kept whatever the scrape confirmed — the merge never removes,
    and a colour a contributor researched stands on its own.
    """
    target_sizes = _sizes_of(target)
    if not target_sizes:
        return combined
    kept = []
    for color in combined.get("colors", []):
        if _publishes(target, color):
            kept.append(color)
            continue
        confirmed: set[tuple] = set()
        for entry in scraped_for:
            if _publishes(entry, color):
                confirmed |= _sizes_of(entry)
        if confirmed >= target_sizes:
            kept.append(color)
        else:
            print(
                f"  Warning: skipped color {color.get('name', '?')!r} - "
                f"the manufacturer does not publish it at every size of this entry "
                f"(confirmed at {sorted(confirmed)})"
            )
    combined["colors"] = kept
    return combined


def update_local_data(
    scraped_entries: list[dict],
    existing_data: dict,
) -> dict:
    """Update local filament data with scraped information.

    This function:
    1. Adds the scraped data to the one catalog entry it matches
    2. Appends scraped data that matches no catalog entry
    3. Preserves existing filaments and colors that weren't scraped
    4. Does NOT delete anything
    5. Does NOT combine existing entries with each other

    A filament the catalog records in several sizes at once is matched by a
    scrape of any one of them, rather than appended beside it as a second
    filament; see ``_covering_key``.

    Existing entries are never combined with each other. Two entries that
    share a material, name and sizes are two entries the catalog holds, and
    whether they are one filament or two is a question for a person, not a
    merge: a refill and a spool of the same weight are different products, and
    folding them together loses the one the scrape never mentioned. The spool
    type is part of the match so that a refill is not read as a spool.
    """
    existing_filaments = existing_data.get("filaments", [])
    existing_keys = [_filament_key(filament) for filament in existing_filaments]

    # Match each scraped entry to the one catalog entry it belongs to. An exact
    # match claims the first entry with that key not yet claimed, so two
    # scraped entries that match two catalog entries sharing a key each land on
    # their own. A scrape of fewer sizes than a catalog entry is read as
    # belonging to the entry that covers it, which several scraps may do.
    claimed = [False] * len(existing_filaments)
    scraped_for: list[list[dict]] = [[] for _ in existing_filaments]
    unmatched: list[dict] = []

    for entry in scraped_entries:
        key = _filament_key(entry)
        target = next((i for i, k in enumerate(existing_keys) if k == key and not claimed[i]), None)
        if target is None:
            covered = _covering_key(key, set(existing_keys))
            if covered is not None:
                target = next((i for i, k in enumerate(existing_keys) if k == covered), None)
        if target is None:
            unmatched.append(entry)
        else:
            claimed[target] = True
            scraped_for[target].append(entry)

    # Add the scraped data to each catalog entry it matched, and leave the rest
    # exactly as they were.
    updated_filaments = []
    for i, filament in enumerate(existing_filaments):
        if not scraped_for[i]:
            updated_filaments.append(filament)
            continue
        combined = _combine_scraped_entries(scraped_for[i], existing_keys[i])
        if combined is None:
            updated_filaments.append(filament)
            continue
        combined = _drop_unconfirmed_colors(combined, filament, scraped_for[i])
        merged = merge_filament_data(combined, filament)
        # Preserve temperatures from existing if they exist (scraped data is already merged)
        # Only overwrite if the scraped data didn't set them
        if "extruder_temp_range" not in merged and filament.get("extruder_temp_range") is not None:
            merged["extruder_temp_range"] = filament["extruder_temp_range"]
        if "bed_temp_range" not in merged and filament.get("bed_temp_range") is not None:
            merged["bed_temp_range"] = filament["bed_temp_range"]
        updated_filaments.append(merged)

    # Append scraped entries that matched no catalog entry, combined by their
    # key so that one filament published in several sizes is one entry.
    unmatched_lookup: dict[tuple, list[dict]] = {}
    for entry in unmatched:
        unmatched_lookup.setdefault(_filament_key(entry), []).append(entry)
    for key, entries in unmatched_lookup.items():
        combined = _combine_scraped_entries(entries, key)
        if combined is not None:
            updated_filaments.append(combined)

    return {"manufacturer": existing_data.get("manufacturer", "Unknown"), "filaments": updated_filaments}
