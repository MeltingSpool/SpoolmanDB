import argparse
import sys
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from urllib.parse import urlparse

import jsonschema
from unidecode import unidecode

from scripts.lib.data_semantics import check_source_data_semantics
from scripts.lib.duplicate_guard import check_duplicate_candidates
from scripts.lib.ignored_warnings import compute_warning_hash, get_ignored_warning_ids, load_ignored_warnings

FORMAT_CHECKER = jsonschema.FormatChecker()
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


@FORMAT_CHECKER.checks("uri")
def _check_uri(val):
    if not isinstance(val, str):
        return True
    try:
        parsed = urlparse(val)
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc and parsed.hostname)
    except Exception:
        return False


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
) -> tuple[list[tuple[str, str | None]], list[tuple[str, str | None]]]:
    """Copy the source-name checks used by lint_filaments.py."""
    errors: list[tuple[str, str | None]] = []
    warnings: list[tuple[str, str | None]] = []

    if color_count > 1 and PLACEHOLDER not in name:
        errors.append(
            (
                f"name {name!r} is missing the {PLACEHOLDER} placeholder",
                f'Use "name": "{PLACEHOLDER}"',
            )
        )
        return errors, warnings

    if not name or name != name.strip() or "  " in name:
        errors.append(
            (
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
                f"name {name!r} is just the material, which is already in the material field",
                f'use "name": "{PLACEHOLDER}"',
            )
        )
    elif _material in remainder or base_material(_material) in remainder:
        if not (_material == "pp" and " pp " not in remainder):
            warnings.append(
                (
                    f"name {name!r} repeats the material name",
                    "the material is already a field, drop it from the name unless "
                    "it is genuinely part of the product name",
                )
            )

    if remainder in {_manufacturer, _manufacturer + _material}:
        errors.append(
            (
                f"name {name!r} is just the manufacturer, which is already in the manufacturer field",
                f'use "name": "{PLACEHOLDER}"',
            )
        )
    elif _manufacturer and _manufacturer in remainder:
        warnings.append(
            (
                f"name {name!r} repeats the manufacturer name",
                "the manufacturer is already a field, drop it from the name unless "
                "it is genuinely part of the product name",
            )
        )

    return errors, warnings


def check_multicolor_name(
    filament: dict,
) -> tuple[list[tuple[str, str | None]], list[tuple[str, str | None]]]:
    """Warn when a name implies multiple colors but every hex is a single swatch."""
    errors: list[tuple[str, str | None]] = []
    warnings: list[tuple[str, str | None]] = []

    name = filament.get("name", "")
    if not MULTICOLOR_NAME.search(name):
        return errors, warnings

    colors = filament.get("colors", [])
    if any(isinstance(color.get("hex"), list) for color in colors):
        # At least one colorway already documents the multi-color swatches.
        return errors, warnings

    warnings.append(
        (
            f"name {name!r} implies multiple colors but every color has a single hex swatch",
            "multi-color filaments set hex to a list of two or more swatches plus "
            "multi_color_direction (see CONTRIBUTING.md)",
        )
    )

    return errors, warnings


def check_colors(
    filament: dict,
) -> tuple[list[tuple[str, str | None]], list[tuple[str, str | None]]]:
    """Copy the source-color checks used by lint_filaments.py."""
    errors: list[tuple[str, str | None]] = []
    warnings: list[tuple[str, str | None]] = []
    seen: dict[str, int] = {}

    for i, color in enumerate(filament.get("colors", [])):
        name = color.get("name", "")

        if PLACEHOLDER in name:
            errors.append(
                (
                    f"color name {name!r} contains {PLACEHOLDER}",
                    "the placeholder belongs in the filament name field; this field " "takes the literal color name",
                )
            )
        if name != name.strip() or "  " in name:
            errors.append(
                (
                    f"color name {name!r} has leading, trailing or doubled whitespace",
                    None,
                )
            )

        key = squash(name)
        if key in seen:
            errors.append(
                (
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
                        f"color {name!r} uses the pure CSS value {value!r}",
                        "real filament rarely lands exactly on a web colour; take it " "from a product photo",
                    )
                )

    return errors, warnings


def check_numbers(
    filament: dict,
) -> tuple[list[tuple[str, str | None]], list[tuple[str, str | None]]]:
    """Copy the numeric checks used by lint_filaments.py."""
    errors: list[tuple[str, str | None]] = []
    warnings: list[tuple[str, str | None]] = []

    material = filament["material"]
    band = DENSITY_BANDS.get(base_material(material))
    density = filament["density"]
    if band and not (band[0] <= density <= band[1]):
        warnings.append(
            (
                f"density {density} is outside the usual {band[0]}-{band[1]} for {material}",
                "fine if the manufacturer publishes it (filled and foaming filaments "
                "differ a lot); link the source in the PR",
            )
        )

    for field, (lo, hi) in TEMP_BANDS.items():
        if field in filament and not (lo <= filament[field] <= hi):
            errors.append(
                (
                    f"{field} {filament[field]} is outside {lo}-{hi}",
                    None,
                )
            )
        # Reversed ranges (min > max) are reported by check_source_data_semantics.
        rng = filament.get(f"{field}_range")
        if rng and field in filament and not (rng[0] <= filament[field] <= rng[1]):
            errors.append(
                (
                    f"{field} {filament[field]} lies outside its own {field}_range {rng}",
                    None,
                )
            )

    combos = len(filament.get("weights", [])) * len(filament.get("diameters", [])) * len(filament.get("colors", []))
    if combos > 60:
        warnings.append(
            (
                f"expands to {combos} database entries",
                "every weight x diameter x colour combination is generated; split the "
                "object up if some of those combinations are not actually sold",
            )
        )

    return errors, warnings


def print_findings(
    label: str,
    where: str,
    errors: list[tuple[str, str | None]],
    warnings: list[tuple[str, str | None]],
    ignored_ids: set | None = None,
) -> bool:
    """Print lint findings; return True if any error was found."""
    for message, hint in errors:
        print(f"ERROR {label}: {where}: {message}")
        if hint:
            print(f"  Hint: {hint}")

    # Filter warnings based on ignored_ids
    if ignored_ids is None:
        ignored_ids = set()

    for message, hint in warnings:
        warning_hash = compute_warning_hash(label, message)
        if warning_hash in ignored_ids:
            continue
        print(f"WARN {label}: {where}: {message}")
        if hint:
            print(f"  Hint: {hint}")

    return bool(errors)


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def validate_against(
    schema_path: Path,
    schema: dict,
    data,
    data_name: str,
) -> bool:
    """Validate already-loaded JSON data against a schema; print and fail on error."""
    try:
        jsonschema.validate(instance=data, schema=schema, format_checker=FORMAT_CHECKER)
        return True
    except Exception as e:
        print(f"Validation failed for {data_name} with schema {schema_path.name}:")
        print(e)
        return False


def lint_sources(schema_path: Path, schema: dict, sources: dict[str, dict], ignored_ids: set | None = None) -> bool:
    """Run schema and name/color/number checks over already-loaded source files."""
    all_valid = True

    if ignored_ids is None:
        ignored_ids = set()

    for fname, data in sources.items():
        try:
            jsonschema.validate(instance=data, schema=schema, format_checker=FORMAT_CHECKER)
            manufacturer = data.get("manufacturer", "")

            expected_stem = re.sub(r"[^a-z0-9]", "", unidecode(manufacturer.lower()))
            if expected_stem and fname.removesuffix(".json").lower() != expected_stem:
                print(f"WARN name: {fname}: filename does not match manufacturer {manufacturer!r}")
                print(f"  Hint: consider {expected_stem}.json")

            for index, filament in enumerate(data.get("filaments", [])):
                required = {"name", "material", "colors"}
                if not required <= filament.keys():
                    continue
                where = f"{fname} filaments[{index}]"
                if print_findings(
                    "name",
                    where,
                    *check_filament_name(
                        filament["name"],
                        filament["material"],
                        manufacturer,
                        len(filament["colors"]),
                    ),
                    ignored_ids,
                ):
                    all_valid = False
                if print_findings(
                    "multicolor",
                    where,
                    *check_multicolor_name(filament),
                    ignored_ids,
                ):
                    all_valid = False
                if print_findings(
                    "colors",
                    where,
                    *check_colors(filament),
                    ignored_ids,
                ):
                    all_valid = False
                # density/weights/diameters are schema-required, so present
                # once jsonschema validation above has passed.
                if print_findings(
                    "numbers",
                    where,
                    *check_numbers(filament),
                    ignored_ids,
                ):
                    all_valid = False
        except Exception as e:
            print(f"ERROR: Validation failed for {fname} with schema {schema_path.name}:")
            print(e)
            all_valid = False

    return all_valid


def main():
    parser = argparse.ArgumentParser(description="Validate SpoolmanDB data files.")
    args = parser.parse_args()

    materials_schema_path = ROOT / "materials.schema.json"
    materials_data_path = ROOT / "materials.json"
    filaments_schema_path = ROOT / "filaments.schema.json"
    filaments_dir = ROOT / "filaments"

    success = True

    print("Loading materials.json...")
    try:
        materials = load_json(materials_data_path)
    except Exception as e:
        print(f"ERROR Failed to parse {materials_data_path.name}:")
        print(e)
        sys.exit(1)

    print("\nValidating materials.json...")
    if validate_against(
        materials_schema_path,
        load_json(materials_schema_path),
        materials,
        materials_data_path.name,
    ):
        print("✓ materials.json is valid.")
    else:
        print("ERROR materials.json is invalid.")
        sys.exit(1)

    print("\nLoading filaments directory...")
    sources: dict[str, dict] = {}
    for fpath in sorted(filaments_dir.glob("*.json")):
        try:
            with fpath.open(encoding="utf-8") as f:
                sources[fpath.name] = json.load(f)
        except Exception as e:
            print(f"Failed to parse {fpath.name}:")
            print(e)
            success = False

    # Load ignored warnings
    ignored_ids: set = set()
    try:
        ignored_warnings = load_ignored_warnings(ROOT)
        ignored_ids = get_ignored_warning_ids(ignored_warnings)
    except ValueError:
        # If the file is malformed, treat all warnings as active
        pass

    print("\nValidating filaments directory...")
    if lint_sources(filaments_schema_path, load_json(filaments_schema_path), sources, ignored_ids):
        print("✓ All filaments are valid against JSON schema.")
    else:
        # lint_sources will print errors as found
        success = False

    print("\nChecking semantic data integrity...")
    sem_errors, sem_warnings = check_source_data_semantics(
        filaments_dir,
        materials_data_path,
        source_data=sources,
        materials_data=materials,
        ignored_warnings_root=ROOT,
    )
    for warn in sem_warnings:
        print(f"WARN semantics: {warn}")

    if sem_errors:
        for err in sem_errors:
            print(f"ERROR semantics: {err}", file=sys.stderr)
        success = False
    else:
        print("✓ Semantic data integrity passed.")

    print("\nChecking duplicate-candidate review guard...")
    duplicate_errors, duplicate_warnings = check_duplicate_candidates(ROOT, source_data=sources)
    print(f"Duplicate candidates: {len(duplicate_warnings)} existing warning(s), {len(duplicate_errors)} error(s).")
    for warning in duplicate_warnings:
        print(f"WARN duplicates: {warning}")
    for error in duplicate_errors:
        print(f"ERROR duplicates: {error}", file=sys.stderr)
    if duplicate_errors:
        success = False

    compiled_data = ROOT / "filaments.json"
    compiled_schema = ROOT / "filaments.compiled.schema.json"
    if compiled_data.exists():
        print("\nValidating compiled filaments.json...")
        if validate_against(
            compiled_schema,
            load_json(compiled_schema),
            load_json(compiled_data),
            compiled_data.name,
        ):
            print("✓ Compiled filaments.json is valid.")
        else:
            print("ERROR: compiled filaments.json is INVALID.")
            success = False

    if not success:
        print("Errors were detected.")
        sys.exit(1)


if __name__ == "__main__":
    main()
