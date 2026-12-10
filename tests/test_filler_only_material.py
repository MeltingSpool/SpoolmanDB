"""A filler such as CF or GF is never a material on its own."""

import json

import pytest

from scripts.lib.data_semantics import check_source_data_semantics


def check(tmp_path, material, materials):
    sources = tmp_path / "filaments"
    sources.mkdir()
    (sources / "brand.json").write_text(
        json.dumps(
            {
                "manufacturer": "Brand",
                "filaments": [
                    {
                        "name": "{color_name}",
                        "material": material,
                        "density": 1.2,
                        "weights": [{"weight": 1000}],
                        "diameters": [1.75],
                        "colors": [{"name": "Black", "hex": "000000"}],
                    }
                ],
            }
        )
    )
    path = tmp_path / "materials.json"
    path.write_text(json.dumps([{"material": m, "density": 1.2} for m in materials]))
    return check_source_data_semantics(sources, path)[0]


@pytest.mark.parametrize("material", ["CF", "gf", "CF15", "15% Carbon Fibre", "Glass Fiber"])
def test_filler_only_material_is_rejected_in_records_and_materials(tmp_path, material):
    errors = check(tmp_path, material, ["PLA", material])
    assert len(errors) == 2
    assert any("materials.json" in e for e in errors) and any("base polymer" in e for e in errors)


@pytest.mark.parametrize("material", ["PLA-CF", "PA6-GF25", "PC+ABS", "TPU-95A"])
def test_polymers_are_accepted(tmp_path, material):
    assert not check(tmp_path, material, [material])
