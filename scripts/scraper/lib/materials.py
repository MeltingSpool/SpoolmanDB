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

# Materials that are blends rather than a base plus an additive. The same blend
# written with each joiner the manufacturers use reads as the one spelling the
# catalog records, so "PC/PBT" and "PC-PBT" are not read as the plastic PC with
# the word PBT left over.
BLEND_MATERIALS = {
    "PC-ABS": "PC+ABS",
    "PC/ABS": "PC+ABS",
    "PC+ABS": "PC+ABS",
    "PC-PBT": "PC+PBT",
    "PC/PBT": "PC+PBT",
    "PC+PBT": "PC+PBT",
}

# Modifiers that are part of the material rather than the product line:
# fibre additives and TPU shore hardness join with a hyphen,
# flame-retardant and anti-static grades with a plus.
#
# The shore hardness carries two digits before its A or its D. That is what
# keeps the "3D" in "PLA for 3D printing" from reading as a hardness of one:
# no plastic is sold at 3 shore, and every shore hardness the catalog lists is
# written with two.
PLUS_MODIFIERS = ("FR", "ESD")
MODIFIER_PATTERN = re.compile(r"^(?:CF\d*|GF\d*|FR|ESD|\d{2}[AD])$")

# The joiners that belong inside a material name are read as part of the token,
# so that "PC+ABS" and "PETG-CF10" arrive whole. Cutting at the plus instead
# would read "PC+ABS" as the plastic PC with the word ABS left over, which is
# a different material and would quietly mislabel the filament.
#
# The trailing plus is optional and stands alone: "PLA+" is a grade the catalog
# lists, and a joiner with nothing after it is still part of the name.
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+(?:[-/+][A-Za-z0-9]+)*\+?")


def _split_modifier(token: str) -> tuple[str, str, str]:
    """Split "PETG-CF10" into ("PETG", "-", "CF10"), and "PLA" into ("PLA", "", "").

    The middle part is the joiner the manufacturer wrote, which is empty for a
    word that names a plastic on its own.
    """
    parts = re.split(r"([-/+])", token, maxsplit=1)
    return parts[0], parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else ""


def _without_recycled(token: str) -> str:
    """Drop the "r" that marks a recycled plastic, so "rPLA" reads as PLA.

    Only a word that is otherwise a base plastic loses it: "Rainbow" and
    "Reflective" are left alone, and so is a fibre written "rCF", which is not
    a plastic at all.
    """
    if token[:1] in ("r", "R") and token[1:].upper() in BASE_MATERIALS:
        return token[1:]
    return token


def _is_recycled_base(token: str) -> bool:
    """Whether a token names a plastic written with the recycled "r" in front.

    "rPLA" and "rPETG" are recycled grades of the plastic behind them, and a
    grade written in one word with a fibre ("rPLA-CF10") is too. A fibre written
    "rCF" and a word like "Rainbow" are not, for the same reason
    ``_without_recycled`` leaves them alone.
    """
    base, _, _ = _split_modifier(token)
    return base[:1] in ("r", "R") and base[1:].upper() in BASE_MATERIALS


def parse_material(stated: str) -> tuple[str | None, list[str], bool]:
    """Determine the material, the words that name it, and whether it is recycled.

    The published material is the plastic plus any additive that is part of
    the material — a fibre, a flame-retardant grade or a shore hardness.
    Anything else ("Satin", "Pro", "FR V0") is a product line.

    A plastic written with the recycled "r" in front ("rPLA") reads as the
    plastic behind it, and the last value says so: the "r" is a word the
    manufacturer strips from the title along with the material, so a caller that
    does nothing else would fold a recycled black into a regular one. The
    catalog keeps the two apart with a name like ``Recycled {color_name}``, and
    the caller reads this flag to write it.

    Args:
        stated: The material as the manufacturer states it, whether that is a
            specification table or a product title.

    Returns:
        The material, or ``None`` when nothing here names one; the words that
        should be removed from the product title to leave the product line
        behind; and whether the plastic is a recycled grade. A caller with no
        material has nothing to record and should skip the product rather than
        fall back to a plastic it was never told about.
    """
    tokens = TOKEN_PATTERN.findall((stated or "").strip())

    # A blend is its own material, and whatever follows it is a product line.
    for token in tokens:
        if token.upper() in BLEND_MATERIALS:
            return BLEND_MATERIALS[token.upper()], [token], False

    material: str | None = None
    phrase: list[str] = []
    recycled = False
    for token in tokens:
        upper = _without_recycled(token).upper()
        if material is None:
            # "ASA-FR" and "PETG-CF10" name the base and the additive in one word
            base, joiner, suffix = _split_modifier(token)
            base = _without_recycled(base).upper()
            if base in BASE_MATERIALS:
                material = base
                recycled = _is_recycled_base(token)
                phrase.append(token)
                if suffix and MODIFIER_PATTERN.match(suffix.upper()):
                    suffix = suffix.upper()
                    material += ("+" if suffix.startswith(PLUS_MODIFIERS) else "-") + suffix
                elif joiner == "+" and not suffix:
                    # "PLA+" is the grade the catalog spells with a plus and
                    # nothing after it, not the plastic with a mark on it.
                    material += "+"
                continue
            if upper in BASE_MATERIALS:
                material = upper
                recycled = _is_recycled_base(token)
                phrase.append(token)
            continue

        if MODIFIER_PATTERN.match(upper):
            # A material already carrying a plus takes the next grade onto that
            # plus rather than adding a second joiner, so "PLA+" and "FR" read
            # as "PLA+FR" and not as "PLA++FR".
            joiner = "" if material.endswith("+") else ("+" if upper.startswith(PLUS_MODIFIERS) else "-")
            material += joiner + upper
            phrase.append(token)

    return material, phrase, recycled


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
