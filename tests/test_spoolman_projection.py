"""Unit tests for strict Spoolman contract projection architecture."""

import json
from pathlib import Path
import pytest

from scripts.check_spoolman_compat import load_spoolman_contract
from scripts.project_spoolman import (
    get_native_contract,
    project_compiled_records,
    project_single_record,
)

ROOT = Path(__file__).parent.parent
FILAMENTS_JSON_PATH = ROOT / "filaments.json"


@pytest.fixture
def sample_community_record():
    return {
        "id": "branda_pla_plared_1000_175_n",
        "manufacturer": "BrandA",
        "name": "PLA Red",
        "material": "PLA",
        "density": 1.24,
        "weight": 1000,
        "diameter": 1.75,
        "spool_weight": 200,
        "spool_type": "plastic",
        "color_hex": "FF0000",
        "color_hexes": ["FF0000"],
        "extruder_temp": 210,
        "bed_temp": 60,
        "finish": "matte",
        "pattern": "marble",
        "multi_color_direction": "coaxial",
        "country_of_origin": "DE",
        # Extension fields
        "sds_url": "https://example.com/sds.pdf",
        "tds_url": "https://example.com/tds.pdf",
        "sku": ["BA-PLA-RED"],
        "eans": ["1234567890123", "9876543210987"],
        "extra_community_field": "test_val",
    }


def test_native_field_projection_and_extension_stripping(sample_community_record):
    """1. Native fields retained, extension fields stripped, public ID preserved exactly."""
    contract = get_native_contract()
    projected = project_single_record(sample_community_record, contract)

    # Public ID preserved exactly
    assert projected["id"] == "branda_pla_plared_1000_175_n"

    # Native fields present
    assert projected["manufacturer"] == "BrandA"
    assert projected["name"] == "PLA Red"
    assert projected["material"] == "PLA"
    assert projected["density"] == 1.24
    assert projected["weight"] == 1000
    assert projected["diameter"] == 1.75
    assert projected["spool_type"] == "plastic"
    assert projected["color_hexes"] == ["FF0000"]
    assert projected["finish"] == "matte"
    assert projected["pattern"] == "marble"
    assert projected["multi_color_direction"] == "coaxial"

    # Extension fields stripped
    extension_keys = {
        "country_of_origin",
        "sds_url",
        "tds_url",
        "sku",
        "eans",
        "extra_community_field",
    }
    for ext_key in extension_keys:
        assert ext_key not in projected, f"Extension key '{ext_key}' was not stripped from projected output"


def test_project_entire_committed_filaments_json_dataset():
    """8. Project the ENTIRE committed filaments.json. Verify exact ID order & native key matching."""
    if FILAMENTS_JSON_PATH.exists():
        records = json.loads(FILAMENTS_JSON_PATH.read_text(encoding="utf-8"))
    else:
        from scripts.compile_filaments import get_filaments_from_data, load_json

        records = []
        for file in sorted((ROOT / "filaments").glob("*.json")):
            records.extend(get_filaments_from_data(load_json(file)))
        records.sort(key=lambda x: (x["manufacturer"], x["material"], x["name"]))

    contract = get_native_contract()

    # Project the entire dataset
    projected_list = project_compiled_records(records, contract)
    assert len(projected_list) == len(records)

    # Assert all IDs are preserved exactly and in the same order
    src_ids = [r["id"] for r in records]
    proj_ids = [p["id"] for p in projected_list]
    assert src_ids == proj_ids

    # Assert every projected key belongs to pinned contract.fields
    native_keys = set(contract.fields.keys())
    for item in projected_list:
        item_keys = set(item.keys())
        assert item_keys.issubset(native_keys)
        assert "is_refill" not in item
        assert "country_of_origin" not in item


def test_future_contract_field_behavior(sample_community_record):
    """9. Future contract field behavior: if contract adds a new native field, projection includes and validates it."""
    future_contract_source = """
from enum import Enum

from pydantic import BaseModel, Field, RootModel

class SpoolType(Enum):
    PLASTIC = "plastic"
    CARDBOARD = "cardboard"
    METAL = "metal"

class Finish(Enum):
    MATTE = "matte"

class MultiColorDirection(Enum):
    COAXIAL = "coaxial"

class Pattern(Enum):
    MARBLE = "marble"

class ExternalFilament(BaseModel):
    id: str = Field(description="A unique ID for this filament.")
    manufacturer: str = Field(description="Filament manufacturer.")
    name: str = Field(description="Filament name.")
    material: str = Field(description="Filament material.")
    density: float = Field(description="Density in g/cm3.")
    weight: float = Field(description="Net weight of a single spool.")
    diameter: float = Field(description="Diameter in mm.")
    sds_url: str | None = Field(default=None, description="Safety data sheet URL.")

class ExternalFilamentsFile(RootModel):
    root: list[ExternalFilament] = Field(...)
"""
    future_contract = load_spoolman_contract(future_contract_source)
    assert "sds_url" in future_contract.fields

    projected = project_single_record(sample_community_record, future_contract)
    assert projected["sds_url"] == "https://example.com/sds.pdf"
    assert "tds_url" not in projected
    assert "is_refill" not in projected
