"""A filler such as CF or GF is never a material on its own."""

from pathlib import Path

import pytest

from scripts.lib.data_semantics import check_filament_semantics, check_materials_fillers, known_materials


def check(material, materials):
    materials_data = [{"material": m, "density": 1.2} for m in materials]
    filament = {
        "name": "{color_name}",
        "material": material,
        "density": 1.2,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Black", "hex": "000000"}],
    }
    errors, _warnings = check_filament_semantics("Brand", filament, known_materials(materials_data))
    errors = [message for _category, message, _hint in errors]
    errors += check_materials_fillers(materials_data, Path("materials.json"))
    return errors


@pytest.mark.parametrize("material", ["CF", "gf", "CF15", "15% Carbon Fibre", "Glass Fiber"])
def test_filler_only_material_is_rejected_in_records_and_materials(material):
    errors = check(material, ["PLA", material])
    assert len(errors) == 2
    assert any("materials.json" in e for e in errors) and any("base polymer" in e for e in errors)


@pytest.mark.parametrize("material", ["PLA-CF", "PA6-GF25", "PC+ABS", "TPU-95A"])
def test_polymers_are_accepted(material):
    assert not check(material, [material])
