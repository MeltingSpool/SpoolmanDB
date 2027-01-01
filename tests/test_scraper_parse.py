"""Unit tests for the value readers, ``scripts/scraper/lib/parse.py``.

These read the numbers a manufacturer publishes out of its own text and turn
them into the values the catalog records. A misread here is silent: the catalog
gets a number that looks measured rather than a run that failed, so the
spellings that are easy to get wrong are the ones worth pinning down.
"""

from scripts.scraper.lib.parse import (
    parse_diameter,
    parse_number,
    parse_spec_table,
    parse_temp_range,
    parse_weight_grams,
)

# ----------------------------------------------------------------------
# The decimal separator
# ----------------------------------------------------------------------


def test_a_comma_is_read_as_the_decimal_separator():
    # "1,24 g/cm3" used to read as 1.0: the digits before the comma were taken
    # and the rest discarded, which is a density wrong by a fifth and looks
    # nothing like a guess.
    assert parse_number("1,24 g/cm3") == 1.24
    assert parse_number("+/- 0,05 mm") == 0.05


def test_a_dot_is_still_read_as_the_decimal_separator():
    assert parse_number("1.24 g/cm³") == 1.24
    assert parse_number("+/- 0.05 mm") == 0.05


def test_a_diameter_written_with_a_comma_is_read():
    # The same defect as the density, and a worse one: a diameter that will not
    # read leaves the variant without a size, and the product is dropped.
    assert parse_diameter("1,75 mm") == 1.75
    assert parse_diameter("1,75") == 1.75
    assert parse_diameter("2,85 mm") == 2.85


def test_a_weight_written_with_a_comma_is_read():
    assert parse_weight_grams("1,000 kg") == 1000.0
    assert parse_weight_grams("0,5 kg") == 500.0


# ----------------------------------------------------------------------
# What the readers will not invent
# ----------------------------------------------------------------------


def test_a_value_that_states_no_number_reads_as_none():
    assert parse_number("no value") is None
    assert parse_number("") is None
    assert parse_diameter("no value") is None
    assert parse_weight_grams("no value") is None
    assert parse_temp_range("no value") is None


def test_a_diameter_is_read_from_a_bare_number_and_a_unit_alike():
    # The specification table publishes a bare number, the feed a unit.
    assert parse_diameter("1.75") == 1.75
    assert parse_diameter("1.75 mm") == 1.75
    assert parse_diameter("1.75mm") == 1.75


def test_a_kilogram_weight_is_converted_to_grams():
    assert parse_weight_grams("2.3 Kg") == 2300.0
    assert parse_weight_grams("500g") == 500.0


def test_a_temperature_range_is_read_as_two_values():
    assert parse_temp_range("190 - 220 °C") == [190, 220]
    assert parse_temp_range("235&nbsp;-&nbsp;260&nbsp;°C".replace("&nbsp;", " ")) == [235, 260]


# ----------------------------------------------------------------------
# The specification table
# ----------------------------------------------------------------------


def test_a_specification_table_is_read_into_label_and_value():
    html = """
    <table>
      <tr><th>Material</th><td>PLA</td></tr>
      <tr><td>Density</td><td>1.24&nbsp;g/cm³</td></tr>
    </table>
    """
    # The entities are resolved before the tags are stripped, so a value written
    # as "1.24&nbsp;g/cm³" is read as the number it is rather than as nothing.
    assert parse_spec_table(html) == {"Material": "PLA", "Density": "1.24 g/cm³"}


def test_a_page_with_no_table_reads_as_no_specifications():
    assert parse_spec_table("<p>No specifications published.</p>") == {}
