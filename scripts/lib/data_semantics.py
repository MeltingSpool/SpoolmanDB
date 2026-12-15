"""Semantic data integrity checks for SpoolmanDB source files."""

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional

from scripts.lib.ignored_warnings import (
    compute_warning_hash,
    get_ignored_warning_ids,
    load_ignored_warnings,
)

# A filler is not a polymer, with or without a loading (CF, GF15, 15% Carbon Fiber).
FILLER_ONLY = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%\s*)?(?:cf|gf|(?:carbon|glass)[ -]?fib(?:er|re))(?:[ -]?\d+(?:\.\d+)?\s*%?)?",
    re.IGNORECASE,
)

# A single per-filament finding: (category, message, hint).
TaggedFinding = tuple[str, str, str | None]
# (errors, warnings), each a list of TaggedFinding.
CheckerResult = tuple[list[TaggedFinding], list[TaggedFinding]]


def validate_gtin_checksum(gtin_str: str) -> bool:
    """Validate GTIN Mod-10 checksum for 8, 12, 13, or 14 digit strings."""
    if not isinstance(gtin_str, str) or not gtin_str.isdigit():
        return False
    if len(gtin_str) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in gtin_str]
    check_digit = digits[-1]
    payload = digits[:-1]
    payload.reverse()
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(payload))
    calculated = (10 - (total % 10)) % 10
    return check_digit == calculated


# ---------------------------------------------------------------------------
# Per-filament checks (name, multi-color, colour, numeric)
# ---------------------------------------------------------------------------

PLACEHOLDER = "{color_name}"

# From lint_filaments.py: real filament rarely lands exactly on a web colour.
PURE_HEX_OK = {"000000", "ffffff"}

# Typical density (g/cm3) bands per base material; out-of-band is a warning,
# not an error, since filled and foaming filaments differ a lot.
DENSITY_BANDS = {
    "PLA": (1.15, 1.35),
    "PETG": (1.20, 1.32),
    "ABS": (1.00, 1.10),
    "ASA": (1.02, 1.15),
    "TPU": (1.10, 1.30),
    "PC": (1.15, 1.25),
    "PVA": (1.20, 1.30),
    "HIPS": (1.00, 1.10),
    "PCTG": (1.20, 1.30),
}

# Plausible temperature (C) bands; out-of-band is an error.
TEMP_BANDS = {
    "extruder_temp": (150, 450),
    "bed_temp": (0, 160),
}

# Words in a filament name that imply the filament carries more than one color;
# such filaments should carry multi-color hex arrays (see CONTRIBUTING.md).
# Deliberately narrow: "colorful" (Protopasta) and "UV Shift" (Polymaker) are
# single-color products and must not match.
MULTICOLOR_NAME = re.compile(
    r"\b(?:"
    r"multi[-\s]?colou?rs?"
    r"|bi[-\s]?colou?rs?"
    r"|dual[-\s]?colou?rs?"
    r"|tri[-\s]?colou?rs?"
    r"|triple[-\s]?colou?rs?"
    r"|quad[-\s]?colou?rs?"
    r"|four[-\s]?colou?rs?"
    r"|gradient"
    r"|rainbow"
    r"|chameleon"
    r")\b",
    re.IGNORECASE,
)


def base_material(material: str) -> str:
    return re.split(r"[-+]", material)[0]


def squash(text: str) -> str:
    """Lowercase text and drop separators for stable name comparisons."""
    return re.sub(r"[^a-z0-9]+", "", text.lower().replace("/", "+"))


def check_filament_name(
    name: str,
    material: str,
    manufacturer: str,
    color_count: int,
) -> CheckerResult:
    """Copy the source-name checks used by lint_filaments.py.

    Findings are tagged with the ``name`` category.
    """
    errors: list[TaggedFinding] = []
    warnings: list[TaggedFinding] = []

    if color_count > 1 and PLACEHOLDER not in name:
        errors.append(
            (
                "name",
                f"name {name!r} is missing the {PLACEHOLDER} placeholder",
                f'Use "name": "{PLACEHOLDER}"',
            )
        )
        return errors, warnings

    if not name or name != name.strip() or "  " in name:
        errors.append(
            (
                "name",
                f"name {name!r} is empty or has leading, trailing or doubled whitespace",
                None,
            )
        )

    remainder = squash(name.replace(PLACEHOLDER, ""))
    _material = squash(material)
    _manufacturer = squash(manufacturer)

    if remainder in {_material, base_material(_material)}:
        errors.append(
            (
                "name",
                f"name {name!r} is just the material, which is already in the material field",
                f'use "name": "{PLACEHOLDER}"',
            )
        )
    elif _material in remainder or base_material(_material) in remainder:
        if not (_material == "pp" and " pp " not in remainder):
            warnings.append(
                (
                    "name",
                    f"name {name!r} repeats the material name",
                    "the material is already a field, drop it from the name unless "
                    "it is genuinely part of the product name",
                )
            )

    if remainder in {_manufacturer, _manufacturer + _material}:
        errors.append(
            (
                "name",
                f"name {name!r} is just the manufacturer, which is already in the manufacturer field",
                f'use "name": "{PLACEHOLDER}"',
            )
        )
    elif _manufacturer and _manufacturer in remainder:
        warnings.append(
            (
                "name",
                f"name {name!r} repeats the manufacturer name",
                "the manufacturer is already a field, drop it from the name unless "
                "it is genuinely part of the product name",
            )
        )

    return errors, warnings


def check_multicolor_name(
    filament: dict,
) -> CheckerResult:
    """Warn when a name implies multiple colors but every hex is a single swatch.

    Findings are tagged with the ``multicolor`` category.
    """
    errors: list[TaggedFinding] = []
    warnings: list[TaggedFinding] = []

    name = filament.get("name", "")

    for color in filament.get("colors", []):
        color_name = name.replace(PLACEHOLDER, color.get("name", ""))
        if MULTICOLOR_NAME.search(color_name) and not isinstance(color.get("hex"), list):
            warnings.append(
                (
                    "multicolor",
                    f"color {color_name!r} implies multiple colors but only has a single hex swatch",
                    "multi-color filaments set hex to a list of two or more swatches plus " "multi_color_direction",
                )
            )

    return errors, warnings


def check_colors(
    filament: dict,
) -> CheckerResult:
    """Copy the source-color checks used by lint_filaments.py.

    Findings are tagged with the ``colors`` category.
    """
    errors: list[TaggedFinding] = []
    warnings: list[TaggedFinding] = []
    seen: dict[str, int] = {}

    for i, color in enumerate(filament.get("colors", [])):
        name = color.get("name", "")

        if PLACEHOLDER in name:
            errors.append(
                (
                    "colors",
                    f"color name {name!r} contains {PLACEHOLDER}",
                    "the placeholder belongs in the filament name field; this field " "takes the literal color name",
                )
            )
        if name != name.strip() or "  " in name:
            errors.append(
                (
                    "colors",
                    f"color name {name!r} has leading, trailing or doubled whitespace",
                    None,
                )
            )

        key = squash(name)
        if key in seen:
            errors.append(
                (
                    "colors",
                    f"duplicate color name {name!r} (also at color[{seen[key]}])",
                    None,
                )
            )
        else:
            seen[key] = i

        # The hex shape (swatch or multi-color array) is enforced by the
        # schema; tie multi-color arrays to multi_color_direction here.
        hex_value = color.get("hex")
        if isinstance(hex_value, list) != ("multi_color_direction" in color or "multi_color_direction" in filament):
            errors.append(
                (
                    "colors",
                    f"color {name!r}: multi-color hex and multi_color_direction must be set together",
                    None,
                )
            )

        if isinstance(hex_value, list):
            hex_values = hex_value
        elif hex_value is not None:
            hex_values = [hex_value]
        else:
            hex_values = []
        for value in hex_values:
            v = value.lower()[:6]
            if v not in PURE_HEX_OK and re.fullmatch(r"(00|ff|80|c0|40){3}", v):
                warnings.append(
                    (
                        "colors",
                        f"color {name!r} uses the pure CSS value {value!r}",
                        "real filament rarely lands exactly on a web colour; take it " "from a product photo",
                    )
                )

    return errors, warnings


def check_numbers(
    filament: dict,
) -> CheckerResult:
    """Copy the numeric checks used by lint_filaments.py.

    Findings are tagged per check group: density out-of-band → ``density``,
    temperature problems → ``temp``, entry-count explosion → ``entries``.
    """
    errors: list[TaggedFinding] = []
    warnings: list[TaggedFinding] = []

    material = filament["material"]
    band = DENSITY_BANDS.get(base_material(material))
    density = filament["density"]
    if band and not (band[0] <= density <= band[1]):
        warnings.append(
            (
                "density",
                f"density {density} is outside the usual {band[0]}-{band[1]} for {material}",
                "fine if the manufacturer publishes it (filled and foaming filaments "
                "differ a lot); link the source in the PR",
            )
        )

    for field, (lo, hi) in TEMP_BANDS.items():
        if field in filament and not (lo <= filament[field] <= hi):
            errors.append(
                (
                    "temp",
                    f"{field} {filament[field]} is outside {lo}-{hi}",
                    None,
                )
            )
        # Reversed ranges (min > max) are reported by check_filament_semantics.
        rng = filament.get(f"{field}_range")
        if rng and field in filament and not (rng[0] <= filament[field] <= rng[1]):
            errors.append(
                (
                    "temp",
                    f"{field} {filament[field]} lies outside its own {field}_range {rng}",
                    None,
                )
            )

    combos = len(filament.get("weights", [])) * len(filament.get("diameters", [])) * len(filament.get("colors", []))
    if combos > 60:
        warnings.append(
            (
                "entries",
                f"expands to {combos} database entries",
                "every weight x diameter x colour combination is generated; split the "
                "object up if some of those combinations are not actually sold",
            )
        )

    return errors, warnings


def _known_materials(materials_data: dict) -> Tuple[set, set]:
    """Return (valid_materials, valid_materials_lower) from a parsed materials.json."""
    valid_materials = {m["material"] for m in materials_data if "material" in m}
    valid_materials_lower = {m["material"].lower() for m in materials_data if "material" in m}
    return valid_materials, valid_materials_lower


def check_materials_fillers(materials_data: dict, materials_path: Path) -> List[str]:
    """Errors for filler-only entries in materials.json (a filler is not a polymer)."""
    errors: List[str] = []
    valid_materials, _ = _known_materials(materials_data)
    for mat in sorted(valid_materials):
        if FILLER_ONLY.fullmatch(mat.strip()):
            errors.append(
                f"{materials_path.name}: '{mat}' is a filler, not a material; use a polymer such as PETG-{mat}"
            )
    return errors


def check_filament_semantics(
    manufacturer: str,
    filament: dict,
    valid_materials: set,
    valid_materials_lower: set,
) -> CheckerResult:
    """Semantic checks for a single filament that do not need other files.

    Returns tagged ``(errors, warnings)``. Findings are tagged per check
    group: material problems → ``material``, reversed temperature ranges →
    ``temp``, GTIN length and checksum → ``gtin``. Messages carry the full
    provenance but are not prefixed with the filename, so callers can
    attribute them to the file (or filament) when they render them.
    """
    errors: list[TaggedFinding] = []
    warnings: list[TaggedFinding] = []

    fil_name = filament.get("name", "<unnamed>")

    mat = filament.get("material")
    if mat and FILLER_ONLY.fullmatch(mat.strip()):
        errors.append(
            (
                "material",
                f"manufacturer '{manufacturer}', filament '{fil_name}' uses '{mat}' without a base polymer",
                None,
            )
        )
    elif mat and mat not in valid_materials and mat.lower() not in valid_materials_lower:
        errors.append(
            (
                "material",
                f"manufacturer '{manufacturer}', filament '{fil_name}' references unknown material '{mat}'",
                None,
            )
        )

    for temp_field in ("extruder_temp_range", "bed_temp_range"):
        trange = filament.get(temp_field)
        if trange and isinstance(trange, list) and len(trange) == 2 and trange[0] > trange[1]:
            errors.append(
                (
                    "temp",
                    f"manufacturer '{manufacturer}', filament '{fil_name}' "
                    f"has invalid {temp_field} [{trange[0]}, {trange[1]}]: min > max",
                    None,
                )
            )

    for c in filament.get("colors", []) or []:
        color_name = c.get("name", "<unnamed>")
        for gtin in c.get("eans", []) or []:
            if len(gtin) not in (8, 12, 13, 14):
                errors.append(
                    (
                        "gtin",
                        f"Invalid GTIN length ({len(gtin)}) for '{gtin}': manufacturer '{manufacturer}', "
                        f"filament '{fil_name}', color '{color_name}', field 'eans'",
                        None,
                    )
                )
            elif not validate_gtin_checksum(gtin):
                errors.append(
                    (
                        "gtin",
                        f"Invalid GTIN Mod-10 checksum for '{gtin}': manufacturer '{manufacturer}', "
                        f"filament '{fil_name}', color '{color_name}', field 'eans'",
                        None,
                    )
                )

    return errors, warnings


def check_duplicate_gtins(
    sources: List[Tuple[str, dict]],
    ignored_ids: Optional[set] = None,
) -> List[str]:
    """Duplicate-GTIN warnings across files.

    ``sources`` is a list of ``(filename, data)``. ``ignored_ids`` filters out
    already-reviewed duplicate-GTIN warnings (type ``gtin``).
    """
    warnings: List[str] = []
    if ignored_ids is None:
        ignored_ids = set()

    gtin_locations: Dict[str, List[Tuple[str, str, str, str, str]]] = {}

    for fname, data in sources:
        mfr = data.get("manufacturer", "")
        for fil in data.get("filaments", []):
            fil_name = fil.get("name", "<unnamed>")
            for c in fil.get("colors", []) or []:
                color_name = c.get("name", "<unnamed>")
                for gtin in c.get("eans", []) or []:
                    if gtin not in gtin_locations:
                        gtin_locations[gtin] = []
                    gtin_locations[gtin].append((fname, mfr, fil_name, color_name, "eans"))

    for gtin, locs in sorted(gtin_locations.items()):
        if len(locs) > 1:
            loc_descs = [f"'{l[0]}' ({l[1]} / {l[2]} / {l[3]} / {l[4]})" for l in locs]
            warning_msg = f"Duplicate GTIN '{gtin}' found in {len(locs)} places: {', '.join(loc_descs)}"
            if compute_warning_hash("gtin", warning_msg) not in ignored_ids:
                warnings.append(warning_msg)

    return warnings


def check_source_data_semantics(
    filaments_dir: Path,
    materials_path: Path,
    source_data: Dict[str, dict] | None = None,
    materials_data: dict | None = None,
    ignored_warnings_root: Path | None = None,
) -> Tuple[List[str], List[str]]:
    """Perform semantic validation on source filament JSON files.

    Pass ``source_data`` (filename -> parsed JSON) and/or ``materials_data``
    (parsed materials dict) to reuse data that was already loaded, so the
    files are not opened a second time.

    Pass ``ignored_warnings_root`` to enable ignoring warnings via
    docs/ignored_warnings.json.

    Returns:
        (errors, warnings): Tuple of error message strings and warning message strings.
    """
    errors: List[str] = []
    warnings: List[str] = []

    # Load ignored warnings if root is provided
    ignored_ids: set = set()
    if ignored_warnings_root is not None:
        try:
            ignored_warnings = load_ignored_warnings(ignored_warnings_root)
            ignored_ids = get_ignored_warning_ids(ignored_warnings)
        except ValueError:
            # If the file is malformed, treat all warnings as active
            pass

    if materials_data is None:
        try:
            with materials_path.open(encoding="utf-8") as f:
                materials_data = json.load(f)
        except Exception as exc:
            errors.append(f"Failed to load materials from {materials_path}: {exc}")
            return errors, warnings

    valid_materials, valid_materials_lower = _known_materials(materials_data)
    errors.extend(check_materials_fillers(materials_data, materials_path))

    if source_data is not None:
        sources = list(source_data.items())
    else:
        sources = []
        for fpath in sorted(filaments_dir.glob("*.json")):
            fname = fpath.name
            try:
                with fpath.open(encoding="utf-8") as f:
                    sources.append((fname, json.load(f)))
            except Exception as exc:
                errors.append(f"Failed to parse JSON in {fname}: {exc}")

    for _fname, data in sources:
        mfr = data.get("manufacturer", "")
        if not mfr:
            # Required by the JSON schema; skip without re-reporting here.
            continue
        for fil in data.get("filaments", []):
            fe, fw = check_filament_semantics(mfr, fil, valid_materials, valid_materials_lower)
            # Flattened to plain message strings for this stable entry point;
            # the validator keeps the per-finding categories.
            errors.extend(message for _category, message, _hint in fe)
            warnings.extend(message for _category, message, _hint in fw)

    warnings.extend(check_duplicate_gtins(sources, ignored_ids))

    return errors, warnings
