"""Unit tests for the 123-3D scraper, ``scripts/scraper/scrapers/_1233d.py``.

The parts tested here are the ones that read the manufacturer's own words and
turn them into catalog values: which products are filament, what a product line
and a specification table say about a filament, and what shape an entry comes
out in. Everything is a pure function call on fixtures, so no test reaches the
network; the colour swatches the reader needs are supplied rather than fetched.
"""

from scripts.scraper.lib.Base import ScrapedProduct
from scripts.scraper.lib.materials import default_density
from scripts.scraper.scrapers._1233d import Scraper

# A handful of the manufacturer's own swatch keys, in the shape its stylesheet
# puts them in: the name as it writes it, and one HEX or a list of them.
SWATCHES = {
    "red": ("Red", "D0021B"),
    "blue": ("Blue", "0000AA"),
    "yellow green": ("Yellow Green", "749629"),
    "red / green": ("Red / Green", ["D0021B", "749629"]),
    "dark grey": ("Dark Grey", "333333"),
}


def _scraper() -> Scraper:
    """A scraper that will not reach the network.

    The swatches are read from the manufacturer's stylesheet once per run. They
    are supplied here so that the readers can be tested against names the
    manufacturer actually publishes.
    """
    scraper = Scraper()
    scraper._swatches = dict(SWATCHES)
    return scraper


# The "Product Specifications" table the manufacturer publishes on a product
# page, as 123-3D's PLA Matte states it.
SPECS = {
    "Brand": "123-3D",
    "Material": "PLA Matte",
    "Density": "1.24 g/cm³",
    "Max Deviation": "+/- 0.05 mm",
    "Nozzle Temp Range": "190 - 235 °C",
    "Heated Bed Temp": "0 - 50 °C",
}


def _feed_product(**overrides) -> dict:
    """One product as 123-3D's ``products.json`` feed publishes it.

    The feed describes a product's options by name and position, and a variant
    carries its values under ``option1``, ``option2`` and so on, so the fixture
    is written the way the manufacturer writes it rather than the way a reader
    would prefer it.
    """
    product = {
        "id": 8123456,
        "handle": "123-3d-pla-matte",
        "title": "123-3D PLA Matte Filament 1.75mm 1kg",
        "vendor": "123-3D",
        "product_type": "Filament",
        "body_html": "<p>Our matte PLA.</p>",
        "options": [
            {"name": "Colour", "position": 1},
            {"name": "Amount", "position": 2},
            {"name": "Filament Diameter", "position": 3},
        ],
        "variants": [
            {"option1": "Red", "option2": "1kg", "option3": "1.75mm", "sku": "DHM00100", "available": True},
            {"option1": "Black", "option2": "1kg", "option3": "1.75mm", "sku": "DHM00102", "available": True},
        ],
    }
    product.update(overrides)
    return product


def _product(**overrides) -> ScrapedProduct:
    """One scraped product, as ``_parse_product`` would have returned it."""
    product: ScrapedProduct = {
        "product_name": "123-3D PLA Matte Filament 1.75mm 1kg Red",
        "handle": "123-3d-pla-matte",
        "material": "PLA",
        "product_line": "Matte",
        "specs": {"Material": "PLA"},
        "variants": [{"color": "Red", "weight": 1000.0, "diameter": 1.75, "sku": "DHM00147"}],
        "colors": [{"name": "Red", "hex": "D0021B"}],
        "available_weights": [1000.0],
        "available_diameters": [1.75],
    }
    product.update(overrides)
    return product


# ----------------------------------------------------------------------
# Which products are filament
# ----------------------------------------------------------------------


def test_a_bundle_is_not_a_spool_of_filament():
    assert Scraper._is_filament({"product_type": "Bundle", "title": "PLA Filament"}) is False


def test_pellets_are_not_a_spool_of_filament():
    # The catalog files its pellets under no product type, so the title is all
    # there is to go on.
    assert Scraper._is_filament({"product_type": "", "title": "PLA Pellet 25kg"}) is False


def test_a_spool_of_filament_is_one():
    assert Scraper._is_filament({"product_type": "Filament", "title": "123-3D PLA Filament"}) is True


# ----------------------------------------------------------------------
# The product line
# ----------------------------------------------------------------------


def test_the_manufacturer_the_material_and_the_sizes_come_off_a_title():
    assert Scraper()._title_fragments("123-3D PLA Matte Filament 1.75mm 1kg Red", ["PLA"]) == ["Matte", "Red"]


def test_a_material_ending_in_a_joiner_comes_off_a_title_too():
    # "PLA+" ends in a character that is not a word character, so a trailing \b
    # after it matches nothing and the material is left in the product line.
    assert Scraper()._title_fragments("123-3D PLA+ Matte Filament", ["PLA+"]) == ["Matte"]


def test_a_product_line_naming_a_trick_is_recorded():
    scraper = _scraper()
    assert scraper._name_attributes("Glow in the Dark") == {"glow": True}
    assert scraper._name_attributes("Thermoactive") == {"multi_color_direction": "thermal"}
    assert scraper._name_attributes("") == {}


# ----------------------------------------------------------------------
# The colour names
# ----------------------------------------------------------------------


def test_a_gradient_is_written_the_way_the_catalog_writes_several_colours():
    scraper = _scraper()
    assert scraper._format_color_name("Red") == "Red"
    assert scraper._format_color_name("red / green") == "Red/Green"
    assert scraper._format_color_name("dark grey") == "Dark Grey"


# ----------------------------------------------------------------------
# The swatch stylesheet
# ----------------------------------------------------------------------


def test_a_six_digit_hex_is_read_as_published():
    assert Scraper._parse_swatch("--swatch-color: #D0021B;") == "D0021B"


def test_a_three_digit_hex_is_spelled_the_way_the_catalog_records_it():
    # #1A1 and #1A1A1A are the same colour in CSS, so this is a spelling of a
    # value the manufacturer published rather than a value of our own.
    assert Scraper._parse_swatch("--swatch-color: #1A1;") == "11AA11"


def test_a_hex_that_stops_inside_a_longer_run_is_not_read_short():
    # Python's alternation is ordered and nothing anchors the pattern, so a
    # three-digit alternative listed first would read #1A1A1A as #1A1.
    assert Scraper.HEX_PATTERN.findall("#1A1A1A #D0021B #1A1") == ["1A1A1A", "D0021B", "1A1"]


def test_a_gradient_is_read_as_the_colours_it_repeats():
    # A gradient repeats each colour as it stops, so each is kept once, in order.
    gradient = "--swatch-image: linear-gradient(#D0021B 0%, #0000AA 50%, #D0021B 100%);"
    assert Scraper._parse_swatch(gradient) == ["D0021B", "0000AA"]


def test_a_declaration_that_states_no_colour_is_not_a_swatch():
    assert Scraper._parse_swatch("--swatch-size: 24px;") is None


# ----------------------------------------------------------------------
# The specification table
# ----------------------------------------------------------------------


def test_a_row_is_read_by_its_label_rather_than_by_containing_it():
    # "Filament Diameter" is not a statement about the surface of the filament,
    # so a label that merely contains the field's name is not read as it.
    assert Scraper._spec_value({"Filament Diameter": "1.75 mm"}, "diameter") == ""
    assert Scraper._spec_value({"Finish": "Matte", "Material": "PLA"}, "finish") == "Matte"
    assert Scraper._spec_value({"Material": "PLA"}, "finish") == ""


# ----------------------------------------------------------------------
# The surface properties
# ----------------------------------------------------------------------


def test_a_finish_the_manufacturer_names_in_the_product_line_is_read():
    assert Scraper()._surface_properties("Matte", {}, "PLA") == {"finish": "matte"}
    assert Scraper()._surface_properties("Gloss", {}, "PLA") == {"finish": "glossy"}


def test_a_qualifier_that_denies_the_finish_is_not_read_as_it():
    # A "semi-matte" finish is not a matte one and a "low-gloss" one is not a
    # glossy one, so both qualifiers are excluded.
    assert Scraper()._surface_properties("Semi-matte", {}, "PLA") == {}
    assert Scraper()._surface_properties("Low-gloss", {}, "PLA") == {}


def test_a_specification_row_is_read_before_the_product_line():
    # A row named after the field is an explicit statement about the filament;
    # the product line's name is what the manufacturer called it.
    assert Scraper()._surface_properties("Gloss", {"Finish": "Matte"}, "PLA") == {"finish": "matte"}


def test_a_fibre_named_in_the_material_is_read_when_nothing_else_says():
    # "PLA-CF10" is a filament with carbon fiber in it, so reading that back out
    # of the material restates what the manufacturer published.
    scraper = Scraper()
    assert scraper._surface_properties("", {}, "PLA-CF10") == {"fill": "carbon fiber"}
    assert scraper._surface_properties("", {}, "PETG+GF30") == {"fill": "glass fiber"}
    assert scraper._surface_properties("", {}, "PLA") == {}


def test_a_description_is_not_read_for_a_surface_property():
    # A description is prose about the range rather than a statement about this
    # filament, so "also available in gloss" would mark a matte product glossy.
    product = _feed_product(body_html="<p>Also available in gloss and carbon fiber.</p>")
    entries = _scraper().expand_to_filament_entries([Scraper()._parse_product(product, SPECS)])
    assert entries[0]["finish"] == "matte"
    assert "fill" not in entries[0]


def test_a_product_is_read_into_a_line_of_colours_and_sizes():
    product = _feed_product()
    parsed = Scraper()._parse_product(product, SPECS)
    assert parsed["material"] == "PLA"
    assert parsed["product_line"] == "Matte"
    assert [(v["color"], v["weight"], v["diameter"]) for v in parsed["variants"]] == [
        ("Red", 1000.0, 1.75),
        ("Black", 1000.0, 1.75),
    ]
    assert parsed["colors"][0] == {"name": "Red", "hex": "D0021B", "sku": ["DHM00100"]}


def test_a_product_naming_no_material_is_left_out():
    # Recording a guess would put a material in the catalog that the
    # manufacturer never stated.
    product = _feed_product(title="123-3D Something Filament 1.75mm 1kg")
    assert Scraper()._parse_product(product, {}) is None


def test_a_recycled_product_is_named_recycled_so_it_stands_apart_from_the_plain_one():
    # A recycled black would otherwise read as the same PLA line as a regular
    # black and fold into it, because the "r" is stripped from the title along
    # with the material. The catalog keeps the two apart with "Recycled".
    product = _feed_product(
        title="123-3D rPLA Filament 1.75mm 1kg",
        variants=[{"option1": "Red", "option2": "1kg", "option3": "1.75mm", "sku": "DHM00100", "available": True}],
    )
    parsed = _scraper()._parse_product(product, {"Material": "rPLA"})
    assert parsed["material"] == "PLA"
    assert parsed["product_line"] == "Recycled"
    entries = _scraper().expand_to_filament_entries([parsed])
    assert entries[0]["name"] == "Recycled {color_name}"


# ----------------------------------------------------------------------
# The catalog entries
# ----------------------------------------------------------------------


def test_an_entry_is_written_per_material_name_weight_and_diameter():
    entries = _scraper().expand_to_filament_entries([_product()])
    assert len(entries) == 1
    entry = entries[0]
    assert entry["name"] == "Matte {color_name}"
    assert entry["material"] == "PLA"
    assert entry["weights"] == [{"weight": 1000.0, "spool_type": "plastic"}]
    assert entry["diameters"] == [1.75]
    assert entry["finish"] == "matte"


def test_products_sharing_a_material_name_and_size_collapse_into_one_entry():
    # A glow-in-the-dark TPU is published beside the plain one, and the two are
    # one filament in the catalog, holding every colour.
    scraper = _scraper()
    entries = scraper.expand_to_filament_entries(
        [
            _product(),
            _product(
                variants=[{"color": "Blue", "weight": 1000.0, "diameter": 1.75, "sku": "DHM00148"}],
                colors=[{"name": "Blue", "hex": "0000AA"}],
            ),
        ]
    )
    assert len(entries) == 1
    assert [c["name"] for c in entries[0]["colors"]] == ["Red", "Blue"]


def test_a_density_the_manufacturer_does_not_publish_comes_from_materials_json():
    # CONTRIBUTING.md allows the material's own density where a manufacturer
    # publishes none, and the schema requires one on every entry.
    entries = _scraper().expand_to_filament_entries([_product(specs={"Material": "PLA"})])
    assert entries[0]["density"] == default_density("PLA")


def test_a_density_the_manufacturer_publishes_is_not_replaced():
    entries = _scraper().expand_to_filament_entries([_product(specs={"Material": "PLA", "Density": "1.30"})])
    assert entries[0]["density"] == 1.30
