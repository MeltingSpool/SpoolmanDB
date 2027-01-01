"""Parsing helpers for the values a manufacturer publishes about a filament.

Manufacturers state a filament's physical properties in their own words — in a
Shopify feed field or in an HTML table — rather than in the shape the catalog
records, so the numbers are read back out of that text here. Every function is
pure: it takes the manufacturer's own string and returns the value, or ``None``
when the string states none. Nothing here fetches anything; a caller that reads
a page decides for itself what a page that cannot be fetched means.
"""

import re
from html import unescape

# The structure of the "Product Specifications" table on a product page: the
# tables in a page, the rows of one table, the cells of one row, and a tag to
# strip from a cell before its text is read.
TABLE_PATTERN = re.compile(r"(?s)<table[^>]*>(.*?)</table>")
ROW_PATTERN = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
CELL_PATTERN = re.compile(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>")
TAG_PATTERN = re.compile(r"(?s)<[^>]+>")


def parse_spec_table(html: str) -> dict[str, str]:
    """Read the specification table out of a product page's HTML.

    Returns a mapping of label to value, empty when the page publishes no
    table.
    """
    specs: dict[str, str] = {}
    for table in TABLE_PATTERN.finditer(html):
        for row in ROW_PATTERN.finditer(table.group(1)):
            # The entities are resolved before the tags are stripped, so that a
            # value written as "235&nbsp;-&nbsp;260&nbsp;&deg;C" is read as the
            # number it is. Left as entities, none of the readers below would
            # find anything in it and the specification would read as unstated.
            cells = [
                re.sub(r"\s+", " ", TAG_PATTERN.sub("", unescape(cell))).strip()
                for cell in CELL_PATTERN.findall(row.group(1))
            ]
            if len(cells) >= 2 and cells[0]:
                specs.setdefault(cells[0], cells[1])
    return specs


# A number as a manufacturer writes it. The decimal separator is a dot or a
# comma: a manufacturer whose locale writes "1,24 g/cm³" has stated 1.24, and
# reading only the digits before the separator would put 1.0 in the catalog
# instead — a density that is wrong by a fifth and looks nothing like a guess.
NUMBER_PATTERN = r"\d+(?:[.,]\d+)?"


def _as_float(text: str) -> float:
    """Read a number written with either decimal separator."""
    return float(text.replace(",", "."))


def parse_number(value: str) -> float | None:
    """Read the first number out of a specification value."""
    match = re.search(NUMBER_PATTERN, value or "")
    return _as_float(match.group(0)) if match else None


def parse_weight_grams(value: str) -> float | None:
    """Read a filament weight out of a string such as "2.3 kg" or "500g"."""
    match = re.search(rf"({NUMBER_PATTERN})\s*(kg|kgs|kilograms?|g|grams?)\b", value or "", re.IGNORECASE)
    if not match:
        return None
    weight = _as_float(match.group(1))
    return weight * 1000 if match.group(2).lower().startswith("k") else weight


def parse_diameter(value: str) -> float | None:
    """Read a filament diameter out of a string such as "2.85 mm"."""
    match = re.search(rf"({NUMBER_PATTERN})\s*mm\b", value or "", re.IGNORECASE)
    if match:
        return _as_float(match.group(1))
    # The specification table publishes a bare number ("1.75").
    if re.fullmatch(NUMBER_PATTERN, (value or "").strip()):
        return _as_float(value.strip())
    return None


def parse_temp_range(value: str) -> list[int] | None:
    """Read a temperature range out of a string such as "190 - 220 °C"."""
    match = re.search(r"(\d+)\s*[-–]\s*(\d+)", value or "")
    return [int(match.group(1)), int(match.group(2))] if match else None


def parse_temperature(value: str) -> int | None:
    """Read a single temperature out of a string such as "110 °C"."""
    match = re.search(r"(\d+)", value or "")
    return int(match.group(1)) if match else None
