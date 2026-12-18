import json
from pathlib import Path

import jsonschema
import pytest
from scripts.compile_filaments import (
    expand_filament_data,
    generate_id,
    get_filaments_from_data,
    load_json,
    SpoolType,
    Fill,
    Finish,
    MultiColorDirection,
    normalize_spool_type,
    publish_multi_color_direction,
)
from scripts.validate import _make_validator, _schema_findings

ROOT = Path(__file__).parent.parent


def _compiled_schema() -> dict:
    with (ROOT / "filaments.compiled.schema.json").open(encoding="utf-8") as f:
        return json.load(f)


def test_generate_id_normalization():
    # Test lowercase, ascii-stripping, and space removal
    result = generate_id(
        manufacturer="Bambu Lab",
        name="PLA Basic 🔵 Blue",
        material="PLA",
        weight=1000.0,
        diameter=1.75,
        spool_type=SpoolType.PLASTIC,
    )
    # "🔵" is non-ascii, so encoded to ascii with ignore becomes ""
    # Spaces are stripped. everything becomes lowercase.
    assert result == "bambulab_pla_plabasicblue_1000_175_p"


def test_generate_id_no_spool_type():
    result = generate_id(
        manufacturer="Generic",
        name="Standard",
        material="PETG",
        weight=750.0,
        diameter=2.85,
        spool_type=None,
    )
    assert result == "generic_petg_standard_750_285_n"


def test_expand_filament_data_invalid_hex():
    # No hex specified
    filament_data = {
        "name": "Test PLA",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Red"}],  # missing hex
    }
    with pytest.raises(ValueError, match="has no hex specified"):
        list(expand_filament_data("Test Brand", filament_data))


def test_expand_filament_data_invalid_multicolor():
    # multi-color hex array but no direction
    filament_data = {
        "name": "Test PLA",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Multi", "hex": ["FF0000", "00FF00"]}],
    }
    with pytest.raises(
        ValueError,
        match="has a multi-color hex array but no multi_color_direction is set",
    ):
        list(expand_filament_data("Test Brand", filament_data))

    # direction specified but hex is a single swatch
    filament_data["colors"][0] = {
        "name": "Single",
        "hex": "FF0000",
        "multi_color_direction": MultiColorDirection.COAXIAL,
    }
    with pytest.raises(
        ValueError,
        match="has multi_color_direction set but hex is not a multi-color array",
    ):
        list(expand_filament_data("Test Brand", filament_data))


def test_expand_filament_data_multicolor_hex():
    # A multi-color hex array compiles to color_hexes, with color_hex unset.
    filament_data = {
        "name": "Dual {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000, "spool_type": SpoolType.PLASTIC}],
        "diameters": [1.75],
        "colors": [
            {
                "name": "Red/Blue",
                "hex": ["FF0000", "0000FF"],
                "multi_color_direction": MultiColorDirection.COAXIAL,
            }
        ],
    }
    result = list(expand_filament_data("TestBrand", filament_data))[0]
    assert result["color_hex"] is None
    assert result["color_hexes"] == ["FF0000", "0000FF"]
    assert result["multi_color_direction"] == MultiColorDirection.COAXIAL
    # A direction Spoolman can express is published in both fields.
    assert result["multi_color_direction_ext"] == MultiColorDirection.COAXIAL


def test_expand_filament_data_thermal_direction_is_published_as_null():
    # thermal is source-only: Spoolman's MultiColorDirection enum has no such
    # value and rejects the whole file on one, so it is published as null.
    filament_data = {
        "name": "Thermal {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000, "spool_type": SpoolType.PLASTIC}],
        "diameters": [1.75],
        "colors": [
            {
                "name": "Blue/Black",
                "hex": ["0000FF", "000000"],
                "multi_color_direction": MultiColorDirection.THERMAL,
            }
        ],
    }
    result = list(expand_filament_data("TestBrand", filament_data))[0]
    assert result["multi_color_direction"] is None
    # The value we recorded still ships, in the extension field.
    assert result["multi_color_direction_ext"] == "thermal"
    # The swatches still carry the multi-color information.
    assert result["color_hex"] is None
    assert result["color_hexes"] == ["0000FF", "000000"]
    jsonschema.validate([result], _compiled_schema())


def test_published_directions_match_the_compiled_schema():
    """Every source direction must compile to a value the compiled schema allows,
    and the Spoolman-facing field must not allow one Spoolman would reject."""
    properties = _compiled_schema()["items"]["properties"]
    publishable = set(properties["multi_color_direction"]["enum"])
    extension = set(properties["multi_color_direction_ext"]["enum"])
    for direction in MultiColorDirection:
        published = publish_multi_color_direction(direction)
        assert published in publishable, f"{direction} publishes {published!r}, which Spoolman would reject"
        assert direction in extension, f"{direction} is missing from multi_color_direction_ext"
    # thermal is stripped from the Spoolman-facing field, so it stays out of it.
    assert "thermal" not in publishable


def test_expand_filament_data_valid():
    filament_data = {
        "name": "Super {color_name} PLA",
        "material": "PLA",
        "density": 1.24,
        "weights": [
            {"weight": 1000.0, "spool_weight": 250.0, "spool_type": SpoolType.PLASTIC},
            {"weight": 500.0},
        ],
        "diameters": [1.75, 2.85],
        "colors": [
            {"name": "Fire Red", "hex": "FF0000", "finish": Finish.GLOSSY},
            {"name": "Matte Black", "hex": "000000", "finish": Finish.MATTE},
        ],
    }
    results = list(expand_filament_data("BrandX", filament_data))

    # Total combinations = 2 weights * 2 diameters * 2 colors = 8 filaments
    assert len(results) == 8

    first = results[0]
    assert first["manufacturer"] == "BrandX"
    assert first["name"] == "Super Fire Red PLA"
    assert first["id"] == "brandx_pla_superfireredpla_1000_175_p"
    assert first["weight"] == 1000.0
    assert first["spool_weight"] == 250.0
    assert first["spool_type"] == SpoolType.PLASTIC
    assert first["diameter"] == 1.75
    assert first["color_hex"] == "FF0000"
    assert first["finish"] == Finish.GLOSSY


def test_expand_filament_data_upstream_compatible_name():
    """Compiled name must stay template + color only; material remains a separate field."""
    filament_data = {
        "name": "Plus {color_name}",
        "material": "ABS",
        "density": 1.04,
        "weights": [{"weight": 1000, "spool_type": SpoolType.PLASTIC}],
        "diameters": [1.75],
        "colors": [{"name": "BLACK", "hex": "000000"}],
    }
    result = list(expand_filament_data("AzureFilm", filament_data))[0]
    assert result["name"] == "Plus BLACK"
    assert result["material"] == "ABS"
    assert result["id"] == "azurefilm_abs_plusblack_1000_175_p"


def test_spool_type_normalization_and_id_stability():
    # Test normalization helper
    assert normalize_spool_type(SpoolType.REFILL) == "refill"
    assert normalize_spool_type("refill") == "refill"
    assert normalize_spool_type(None) is None
    with pytest.raises(ValueError, match="Unsupported source spool_type"):
        normalize_spool_type("unknown")
    with pytest.raises(ValueError, match="Unsupported source spool_type"):
        normalize_spool_type("unknow")

    assert normalize_spool_type(SpoolType.PLASTIC) == "plastic"
    assert normalize_spool_type(SpoolType.CARDBOARD) == "cardboard"
    assert normalize_spool_type(SpoolType.METAL) == "metal"
    assert normalize_spool_type("plastic") == "plastic"
    assert normalize_spool_type("cardboard") == "cardboard"
    assert normalize_spool_type("metal") == "metal"
    with pytest.raises(ValueError, match="Unsupported source spool_type"):
        normalize_spool_type("invalid_value")

    # Test expansion with legacy ID metadata and the supported spool types.
    filament_data = {
        "name": "{color_name} PLA",
        "material": "PLA",
        "density": 1.24,
        "weights": [
            {"weight": 1000.0, "spool_type": SpoolType.REFILL},
            {"weight": 900.0},
            {"weight": 1000.0, "spool_type": SpoolType.METAL},
            {"weight": 1000.0, "spool_type": SpoolType.PLASTIC},
            {"weight": 1000.0, "spool_type": SpoolType.CARDBOARD},
        ],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }

    results = list(expand_filament_data("TestBrand", filament_data))
    assert len(results) == 5

    # 1. refill is published as spool_type null (Spoolman rejects "refill") and
    # keeps the _r suffix; the value we recorded travels in spool_type_ext.
    assert results[0]["spool_type"] is None
    assert results[0]["spool_type_ext"] == "refill"
    assert results[0]["id"] == "testbrand_pla_redpla_1000_175_r"

    # 2. An omitted spool type uses the _n suffix, and stays null in both fields.
    assert results[1]["spool_type"] is None
    assert results[1]["spool_type_ext"] is None
    assert results[1]["id"] == "testbrand_pla_redpla_900_175_n"

    # 3. metal -> kept as metal, ID suffix is _m
    assert results[2]["spool_type"] == "metal"
    assert results[2]["spool_type_ext"] == "metal"
    assert results[2]["id"] == "testbrand_pla_redpla_1000_175_m"

    # 4. plastic -> kept as plastic, ID suffix is _p
    assert results[3]["spool_type"] == "plastic"
    assert results[3]["spool_type_ext"] == "plastic"
    assert results[3]["id"] == "testbrand_pla_redpla_1000_175_p"

    # 5. cardboard -> kept as cardboard, ID suffix is _c
    assert results[4]["spool_type"] == "cardboard"
    assert results[4]["spool_type_ext"] == "cardboard"
    assert results[4]["id"] == "testbrand_pla_redpla_1000_175_c"

    # 6. unexpected invalid spool type -> raises KeyError
    with pytest.raises(KeyError):
        generate_id(
            manufacturer="TestBrand",
            name="PLA",
            material="PLA",
            weight=1000.0,
            diameter=1.75,
            spool_type="invalid_value",
        )


def test_is_refill_source_field_is_rejected():
    filament_data = {
        "name": "{color_name} PLA",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000.0, "is_refill": True}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }

    with pytest.raises(ValueError, match="use spool_type 'refill'"):
        list(expand_filament_data("TestBrand", filament_data))


def test_expand_filament_data_fill_metadata():
    filament_data = {
        "name": "Nylon {color_name}",
        "material": "PA",
        "density": 1.14,
        "fill": Fill.CARBON_FIBER,
        "weights": [{"weight": 1000, "spool_type": SpoolType.PLASTIC}],
        "diameters": [1.75],
        "colors": [
            {"name": "Standard CF", "hex": "1A1A1A"},
            {"name": "Custom GF", "hex": "D3D3D3", "fill": Fill.GLASS_FIBER},
        ],
    }

    results = list(expand_filament_data("TestBrand", filament_data))
    assert len(results) == 2

    # Top-level fill passthrough
    assert results[0]["fill"] == Fill.CARBON_FIBER
    assert results[0]["id"] == "testbrand_pa_nylonstandardcf_1000_175_p"

    # Color-level override
    assert results[1]["fill"] == Fill.GLASS_FIBER
    assert results[1]["id"] == "testbrand_pa_nyloncustomgf_1000_175_p"

    # Omitted fill
    no_fill_data = {
        "name": "PLA {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000, "spool_type": SpoolType.PLASTIC}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }
    no_fill_res = list(expand_filament_data("TestBrand", no_fill_data))[0]
    assert no_fill_res["fill"] is None

    # Verify ID is identical whether fill is provided or omitted
    data_without_fill = dict(filament_data)
    del data_without_fill["fill"]
    data_without_fill["colors"] = [{"name": "Standard CF", "hex": "1A1A1A"}]
    res_no_fill_id = list(expand_filament_data("TestBrand", data_without_fill))[0]
    assert results[0]["id"] == res_no_fill_id["id"]

    # Validate against compiled schema
    jsonschema.validate(results, _compiled_schema())


def test_expand_filament_data_tolerance():
    base = {
        "name": "Tol {color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000, "spool_type": SpoolType.PLASTIC}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "FF0000"}],
    }

    # Omitted tolerance compiles to null on every expanded record.
    without = list(expand_filament_data("BrandX", base))
    assert all(r["tolerance"] is None for r in without)
    jsonschema.validate(without, _compiled_schema())

    # A stated tolerance propagates to every expanded record.
    with_tolerance = dict(base, tolerance=0.03)
    results = list(expand_filament_data("BrandX", with_tolerance))
    assert all(r["tolerance"] == 0.03 for r in results)
    jsonschema.validate(results, _compiled_schema())


def test_compiling_sources_produces_schema_valid_output():
    """Compiling the source files must satisfy the compiled schema — a violation
    here means the compile script or the compiled schema is wrong."""
    compiled = []
    for path in sorted((ROOT / "filaments").glob("*.json")):
        compiled.extend(get_filaments_from_data(load_json(path)))
    findings = _schema_findings(_make_validator(_compiled_schema()), compiled, "filaments.json")
    assert not findings, "\n".join(f"{f.location}: {f.message}" for f in findings[:10])
