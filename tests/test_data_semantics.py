"""Unit tests for semantic data integrity checks and GTIN validation."""

import json
from pathlib import Path
import pytest

from scripts.lib.data_semantics import (
    check_duplicate_gtins,
    check_filament_semantics,
    known_materials,
    validate_gtin_checksum,
)

ROOT = Path(__file__).parent.parent

KNOWN = known_materials([{"material": "PLA", "density": 1.24}])


def messages(tagged):
    """Flatten tagged findings to their message strings."""
    return [message for _category, message, _hint in tagged]


def test_gtin_checksum_validation():
    # 1. GTIN-8 valid/invalid
    assert validate_gtin_checksum("01234565")
    assert not validate_gtin_checksum("01234560")

    # 2. GTIN-12 valid/invalid
    assert validate_gtin_checksum("012345678905")
    assert not validate_gtin_checksum("012345678900")

    # 3. GTIN-13 valid/invalid
    assert validate_gtin_checksum("4006381333931")
    assert not validate_gtin_checksum("4006381333930")

    # 4. GTIN-14 valid/invalid
    assert validate_gtin_checksum("10012345678902")
    assert not validate_gtin_checksum("10012345678900")

    # 5. Reject lengths 9, 10, 11 and non-numeric
    assert not validate_gtin_checksum("123456789")  # 9
    assert not validate_gtin_checksum("1234567890")  # 10
    assert not validate_gtin_checksum("12345678901")  # 11
    assert not validate_gtin_checksum("ABCDEFGH")


def test_eans_validation():
    filament = {
        "name": "PLA {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [
            {
                "name": "Red",
                "hex": "FF0000",
                "eans": ["4006381333930"],  # invalid checksum GTIN-13
            }
        ],
    }
    errors, _warnings = check_filament_semantics("BrandA", filament, KNOWN)
    errors = messages(errors)
    assert len(errors) == 1
    assert "Invalid GTIN Mod-10 checksum" in errors[0]
    assert "field 'eans'" in errors[0]


def test_material_referential_integrity():
    # A material in materials.json passes.
    valid = {
        "name": "PLA {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }
    errors, _warnings = check_filament_semantics("BrandA", valid, KNOWN)
    assert errors == []

    # A non-existent material fails.
    invalid = {**valid, "name": "Unknown {color_name}", "material": "NON_EXISTENT_MATERIAL"}
    errors, _warnings = check_filament_semantics("BrandB", invalid, KNOWN)
    assert any("references unknown material 'NON_EXISTENT_MATERIAL'" in e for e in messages(errors))


def test_temperature_range_ordering():
    filament = {
        "name": "PLA {color_name}",
        "material": "PLA",
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }

    # A temperature range ordered correctly passes.
    ordered = {**filament, "extruder_temp_range": [190, 220], "bed_temp_range": [50, 60]}
    errors, _warnings = check_filament_semantics("BrandA", ordered, KNOWN)
    assert errors == []

    # A reversed range fails.
    reversed_range = {**filament, "extruder_temp_range": [220, 190]}
    errors, _warnings = check_filament_semantics("BrandB", reversed_range, KNOWN)
    assert any("invalid extruder_temp_range [220, 190]: min > max" in e for e in messages(errors))


def test_duplicate_ean_reporting():
    # The same GTIN in two files is reported as a warning.
    fil1 = {
        "manufacturer": "BrandA",
        "filaments": [
            {
                "name": "PLA {color_name}",
                "material": "PLA",
                "colors": [{"name": "Red", "hex": "FF0000", "eans": ["4006381333931"]}],
            }
        ],
    }
    fil2 = {
        "manufacturer": "BrandB",
        "filaments": [
            {
                "name": "PLA {color_name}",
                "material": "PLA",
                "colors": [{"name": "Red", "hex": "FF0000", "eans": ["4006381333931"]}],
            }
        ],
    }
    warnings = check_duplicate_gtins([("f1.json", fil1), ("f2.json", fil2)])
    assert len(warnings) == 1
    assert "Duplicate GTIN '4006381333931'" in warnings[0]


def test_country_of_origin_enforced_by_schema():
    # ``country_of_origin`` is validated by the schema's ISO 3166-1 alpha-2 enum,
    # not by the semantic layer, so an invalid code is a schema error.
    import jsonschema

    schema = json.loads((ROOT / "filaments.schema.json").read_text(encoding="utf-8"))
    filament = {
        "name": "PLA {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }

    # A valid code passes the schema.
    good = {"manufacturer": "BrandA", "filaments": [{**filament, "country_of_origin": "CN"}]}
    jsonschema.validate(instance=good, schema=schema)

    # A non-code fails the schema.
    bad = {"manufacturer": "BrandB", "filaments": [{**filament, "country_of_origin": "China"}]}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad, schema=schema)


def test_semantics_does_not_duplicate_schema_country_check():
    # The semantic layer must not re-check ``country_of_origin`` (the schema owns it);
    # an invalid code produces no *semantic* error.
    filament = {
        "name": "PLA {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
        "country_of_origin": "China",
    }
    errors, _warnings = check_filament_semantics("BrandB", filament, KNOWN)
    assert not any("country_of_origin" in e for e in messages(errors))
