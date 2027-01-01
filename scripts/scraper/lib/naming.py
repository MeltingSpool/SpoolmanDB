"""Name normalization utilities for filament data."""

import re

from unidecode import unidecode


def slugify(manufacturer: str) -> str:
    """Convert manufacturer name to a standard slug format."""
    return re.sub(r"[^a-z0-9]", "", manufacturer.lower().strip())


def normalize_for_matching(name: str) -> str:
    """Reduce a name to the letters and digits that identify it.

    Punctuation and spacing carry no meaning in a color or product name, so
    they are dropped: a manufacturer that spells a color "Yellow green" is
    naming the same color the catalog writes as "Yellow/Green", and matching on
    the exact string would read that as a second color rather than the same
    one. Accents are transliterated first, so "Gris" and "Grís" agree too.
    """
    return re.sub(r"[^a-z0-9]", "", unidecode(name).lower())
