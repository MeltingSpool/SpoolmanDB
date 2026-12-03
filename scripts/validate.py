import argparse
import sys
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from urllib.parse import urlparse

try:
    import jsonschema
except ImportError:
    print("ERROR: 'jsonschema' package not found.")
    print("Please install it by running: pip install jsonschema")
    sys.exit(1)

FORMAT_CHECKER = jsonschema.FormatChecker()
PLACEHOLDER = "{color_name}"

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
    where: str,
    name: str,
    material: str,
    manufacturer: str,
    color_count: int,
) -> tuple[list[tuple[str, str | None]], list[tuple[str, str | None]]]:
    """Copy the source-name checks used by lint_filaments.py."""
    errors: list[tuple[str, str | None]] = []
    warnings: list[tuple[str, str | None]] = []

    if color_count > 1 and PLACEHOLDER not in name:
        errors.append((
            f"name {name!r} is missing the {PLACEHOLDER} placeholder",
            f'Use "name": "{PLACEHOLDER}"',
        ))
        return errors, warnings

    if not name or name != name.strip() or "  " in name:
        errors.append((
            f"name {name!r} is empty or has leading, trailing or doubled whitespace",
            None,
        ))

    remainder = squash(name.replace(PLACEHOLDER, ""))
    _material = squash(material)
    _manufacturer = squash(manufacturer)

    if remainder in {_material, base_material(_material)}:
        errors.append((
            f"name {name!r} is just the material, which is already in the material field",
            f'use "name": "{PLACEHOLDER}"',
        ))
    elif _material in remainder or base_material(_material) in remainder:
        if not (_material == "pp" and " pp " not in remainder):
            warnings.append((
                f"name {name!r} repeats the material name",
                "the material is already a field, drop it from the name unless "
                "it is genuinely part of the product name",
            ))

    if remainder in {_manufacturer, _manufacturer + _material}:
        errors.append((
            f"name {name!r} is just the manufacturer, which is already in the manufacturer field",
            f'use "name": "{PLACEHOLDER}"',
        ))
    elif _manufacturer and _manufacturer in remainder:
        warnings.append((
            f"name {name!r} repeats the manufacturer name",
            "the manufacturer is already a field, drop it from the name unless "
            "it is genuinely part of the product name",
        ))

    return errors, warnings

def validate_json(schema_path: Path, data_path: Path) -> bool:
    try:
        with schema_path.open(encoding="utf-8") as f:
            schema = json.load(f)
        with data_path.open(encoding="utf-8") as f:
            data = json.load(f)
        
        jsonschema.validate(
            instance=data, schema=schema, format_checker=FORMAT_CHECKER
        )
        return True
    except Exception as e:
        print(f"Validation failed for {data_path.name} with schema {schema_path.name}:")
        print(e)
        return False

def validate_directory(schema_path: Path, dir_path: Path) -> bool:
    all_valid = True
    with schema_path.open(encoding="utf-8") as f:
        schema = json.load(f)
    
    for file in dir_path.glob("*.json"):
        try:
            with file.open(encoding="utf-8") as f:
                data = json.load(f)
            jsonschema.validate(
                instance=data, schema=schema, format_checker=FORMAT_CHECKER
            )
            manufacturer = data.get("manufacturer", "")
            for index, filament in enumerate(data.get("filaments", [])):
                required = {"name", "material", "colors"}
                if not required <= filament.keys():
                    continue
                where = f"{file.name} filaments[{index}]"
                errors, warnings = check_filament_name(
                    where,
                    filament["name"],
                    filament["material"],
                    manufacturer,
                    len(filament["colors"]),
                )
                for message, hint in errors:
                    print(f"ERROR name: {where}: {message}")
                    if hint:
                        print(f"  Hint: {hint}")
                    all_valid = False
                for message, hint in warnings:
                    print(f"WARN name: {where}: {message}")
                    if hint:
                        print(f"  Hint: {hint}")
        except Exception as e:
            print(f"Validation failed for {file.name} with schema {schema_path.name}:")
            print(e)
            all_valid = False
            
    return all_valid

def main():
    parser = argparse.ArgumentParser(description="Validate SpoolmanDB data files.")
    parser.add_argument(
        "--base-ref",
        "--base-baseline",
        dest="base_ref",
        default=None,
        help="Git ref (e.g. commit SHA or 'origin/main') or file path to trusted base baseline manifest for PR checking.",
    )
    parser.add_argument(
        "--strict",
        "--strict-head-sync",
        dest="strict_head_sync",
        action="store_true",
        help="Strict mode: require PR HEAD baseline manifest to match current compiled source manifest exactly.",
    )
    args = parser.parse_args()

    materials_schema = ROOT / "materials.schema.json"
    materials_data = ROOT / "materials.json"
    filaments_schema = ROOT / "filaments.schema.json"
    filaments_dir = ROOT / "filaments"
    
    success = True
    
    print("Validating materials.json...")
    if validate_json(materials_schema, materials_data):
        print("✓ materials.json is valid.")
    else:
        success = False
        
    print("\nValidating filaments directory...")
    if validate_directory(filaments_schema, filaments_dir):
        print("✓ All filaments are valid against JSON schema.")
    else:
        success = False

    from scripts.lib.data_semantics import check_source_data_semantics

    print("\nChecking semantic data integrity...")
    sem_errors, sem_warnings = check_source_data_semantics(filaments_dir, materials_data)
    for warn in sem_warnings:
        print(f"WARN semantics: {warn}")

    if sem_errors:
        for err in sem_errors:
            print(f"ERROR semantics: {err}", file=sys.stderr)
        success = False
    else:
        print("✓ Semantic data integrity passed.")

    from scripts.compile_id_baseline import check_baseline_manifest_detailed

    print("\nChecking Public Compiled ID baseline...")
    if args.base_ref:
        print(f"Trusted BASE baseline ref/file: '{args.base_ref}'")
    if args.strict_head_sync:
        print("Strict mode: HEAD baseline synchronization required.")
    base_result = check_baseline_manifest_detailed(
        filaments_dir=filaments_dir,
        base_baseline_path=args.base_ref,
        strict_head_sync=args.strict_head_sync,
    )
    print(
        f"Baseline: {base_result.stats['baseline_count']} | Current: {base_result.stats['current_count']} | "
        f"Matched: {base_result.stats['matched']} | Added: {base_result.stats['added']} | Removed: {base_result.stats['removed']} | "
        f"Changed: {base_result.stats['changed']} | Rekeyed: {base_result.stats['rekeyed']}"
    )

    for diag in base_result.rekeyed_diagnostics:
        print(f"REKEY baseline: {diag}")

    for diag in base_result.added_diagnostics:
        print(f"WARN baseline: {diag}")

    if base_result.all_errors:
        for err in base_result.all_errors:
            print(f"ERROR baseline: {err}", file=sys.stderr)
        success = False
    else:
        print("✓ Public Compiled ID baseline check passed.")

    from scripts.lib.duplicate_guard import check_duplicate_candidates

    print("\nChecking duplicate-candidate review guard...")
    duplicate_errors, duplicate_warnings = check_duplicate_candidates(ROOT, args.base_ref)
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
        if validate_json(compiled_schema, compiled_data):
            print("✓ Compiled filaments.json is valid.")
        else:
            success = False
        
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    main()
