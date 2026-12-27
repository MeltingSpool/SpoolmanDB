"""The default material data the catalog itself publishes.

``materials.json`` holds the properties of each material the catalog knows
about, and is the last thing a scraper falls back to for a property a
manufacturer does not publish.
"""

import json
import re

from scripts.scraper.lib.path import ROOT

# The densities from materials.json, read once per process so that every
# scraper a run drives shares a single read of the file. None until first read.
_densities: dict[str, float] | None = None


def default_densities() -> dict[str, float]:
    """Read the default densities from materials.json.

    Used when the manufacturer does not publish a density, as the contributing
    guide asks for: ``CONTRIBUTING.md`` requires a density for every filament,
    but most manufacturers do not publish one, so the material's default density
    is what fills the gap. The file is read once per run.
    """
    global _densities
    if _densities is not None:
        return _densities

    try:
        with (ROOT / "materials.json").open("r", encoding="utf-8") as f:
            materials = json.load(f)
    except (OSError, ValueError):
        _densities = {}
        return _densities

    _densities = {
        entry["material"]: entry["density"] for entry in materials if "material" in entry and "density" in entry
    }
    return _densities


def default_density(material: str) -> float | None:
    """Look up a material's default density in materials.json.

    A blend or an additive grade falls back to the density of the plastic
    it is made from, so "PLA-CF10" is covered by "PLA".
    """
    densities = default_densities()
    for candidate in (material, re.split(r"[-+]", material)[0]):
        if candidate in densities:
            return densities[candidate]
    return None
