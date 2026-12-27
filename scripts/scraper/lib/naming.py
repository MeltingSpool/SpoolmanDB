"""Name normalization utilities for filament data."""

import re


def slugify(manufacturer: str) -> str:
    """Convert manufacturer name to a standard slug format."""
    return re.sub(r"[^a-z0-9]", "", manufacturer.lower().strip())
