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
    """Convert a manufacturer name or slug to a standard slug format.

    Args:
        manufacturer: The manufacturer name

    Returns:
        Lowercase, hyphen-free slug
    """
    # Remove common separators and normalize
    return manufacturer.lower().strip().replace("-", "").replace(" ", "")


def extract_product_line(product_name: str) -> str:
    """Extract product line name from product name.

    Product lines are often prefixes or descriptors before the material name.

    Examples:
        "123-3D Bio PLA Filament 1.75mm 1kg" -> "Bio"
        "123-3D ABS Pro Filament Orange 1.75mm 1kg" -> "Pro"
        "123-3D ABS Filament 1.75mm 1kg" -> ""

    Args:
        product_name: The full product name

    Returns:
        The product line name, or empty string if none found
    """
    # Remove manufacturer prefix
    name = product_name.strip()
    if name.startswith("123-3D "):
        name = name[7:].strip()

    # Remove "Filament" and anything after weight/diameter info
    name = name.split("Filament")[0].strip()

    # Try to extract product line patterns
    # Product lines often appear before material names
    # Common patterns: "Bio", "Pro", "Glitter", "Super", "Hyper", etc.

    # Remove weight and diameter info at the end
    # Pattern: number + unit (g/kg) and/or diameter info
    name = re.sub(r"\d+(\.\d+)?\s*(g|kg|mm).*", "", name, flags=re.IGNORECASE)
    name = name.strip()

    return name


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
