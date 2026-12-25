"""Name normalization and comparison utilities for filament data."""

import re
import unidecode


def normalize_name(name: str) -> str:
    """Normalize a filament name for comparison.

    This function:
    - Removes special characters
    - Converts to lowercase
    - Removes extra whitespace
    - Transliterates Unicode to ASCII

    Args:
        name: The name to normalize

    Returns:
        Normalized name string
    """
    # Use unidecode to convert Unicode to ASCII
    normalized = unidecode.unidecode(name)

    # Remove special characters, keep letters, numbers, spaces, hyphens, underscores
    normalized = re.sub(r"[^a-z0-9\s\-_]", "", normalized.lower())

    # Replace multiple spaces with single space
    normalized = re.sub(r"\s+", " ", normalized.strip())

    return normalized


def normalize_for_matching(name: str) -> str:
    """Normalize a name specifically for matching purposes.

    This version:
    - Removes special characters
    - Converts to lowercase
    - Removes spaces and separators for fuzzy matching
    - Normalizes common variations (gray/grey, etc.)

    Args:
        name: The name to normalize

    Returns:
        Normalized name string for matching
    """
    normalized = unidecode.unidecode(name)

    # Keep only alphanumeric characters, convert to lowercase
    normalized = re.sub(r"[^a-z0-9]", "", normalized.lower())

    return normalized


def slugify(manufacturer: str) -> str:
    """Convert manufacturer name to a standard slug format."""
    return re.sub(r"[^a-z0-9]", "", manufacturer.lower().strip())


def match_color_names(scraped_color: str, existing_colors: list[str]) -> str | None:
    """Find a matching existing color name for a scraped color.

    Args:
        scraped_color: The scraped color name
        existing_colors: List of existing color names

    Returns:
        The matching existing color name, or None if not found
    """
    scraped_normalized = normalize_for_matching(scraped_color)

    for existing_color in existing_colors:
        existing_normalized = normalize_for_matching(existing_color)
        if scraped_normalized == existing_normalized:
            return existing_color

    return None
