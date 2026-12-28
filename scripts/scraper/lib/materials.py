"""The material field: how a manufacturer names it, and what the catalog knows.

``material`` is the plastic, not the branding, and it has to mean the same
thing for every manufacturer so that the catalog can group and filter by it.
Two things here help a scraper get it right: reading the material out of what
a manufacturer states, and falling back to the defaults the catalog publishes
in ``materials.json`` for the properties a manufacturer does not.
"""

import json
import re

from scripts.scraper.lib.path import ROOT

# The base materials, as the catalog spells them. Membership is tested exactly,
# so the order of this list does not matter.
BASE_MATERIALS = [
    "PCTG",
    "PETG",
    "PLA",
    "ABS",
    "ASA",
    "TPU",
    "HIPS",
    "PA12",
    "PA6",
    "PC",
    "PET",
    "PA",
]

# Materials that are blends rather than a base plus an additive.
BLEND_MATERIALS = {
    "PC-ABS": "PC+ABS",
    "PC/ABS": "PC+ABS",
    "PC+ABS": "PC+ABS",
}

# Modifiers that are part of the material rather than the product line:
# fibre additives and TPU shore hardness join with a hyphen,
# flame-retardant and anti-static grades with a plus.
PLUS_MODIFIERS = ("FR", "ESD")
MODIFIER_PATTERN = re.compile(r"^(CF\d*|GF\d*|FR|ESD|\d+[AD])$")


def parse_material(stated: str) -> tuple[str | None, list[str]]:
    """Determine the material and the words that name it.

    The published material is the plastic plus any additive that is part of
    the material — a fibre, a flame-retardant grade or a shore hardness.
    Anything else ("Satin", "Pro", "FR V0") is a product line.

    Args:
        stated: The material as the manufacturer states it, whether that is a
            specification table or a product title.

    Returns:
        The material, or ``None`` when nothing here names one, and the words
        that should be removed from the product title to leave the product line
        behind. A caller with no material has nothing to record and should skip
        the product rather than fall back to a plastic it was never told about.
    """
    tokens = re.findall(r"[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)*", (stated or "").strip())

    # A blend is its own material, and whatever follows it is a product line.
    for token in tokens:
        if token.upper() in BLEND_MATERIALS:
            return BLEND_MATERIALS[token.upper()], [token]

    material: str | None = None
    phrase: list[str] = []
    for token in tokens:
        upper = token.upper()
        if material is None:
            # "ASA-FR" names the base and the additive in a single word
            base, separator, suffix = token.partition("-")
            if base.upper() in BASE_MATERIALS:
                material = base.upper()
                phrase.append(token)
                if separator and suffix.upper() in PLUS_MODIFIERS:
                    material += f"+{suffix.upper()}"
                continue
            if upper in BASE_MATERIALS:
                material = upper
                phrase.append(token)
            continue

        if MODIFIER_PATTERN.match(upper):
            joiner = "+" if upper.startswith(PLUS_MODIFIERS) else "-"
            material += joiner + upper
            phrase.append(token)

    return material, phrase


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

    A blend or an additive grade falls back to the density of the plastic it is
    made from, so a grade the catalog does not list on its own is covered by
    the plastic underneath it.
    """
    densities = default_densities()
    for candidate in (material, re.split(r"[-+]", material)[0]):
        if candidate in densities:
            return densities[candidate]
    return None
