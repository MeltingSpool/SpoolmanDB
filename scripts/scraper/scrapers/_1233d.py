"""123-3D scraper for filament data.

Product data (titles, variants, SKUs, colours, diameters and weights) comes from
123-3D's Shopify ``products.json`` feed. The physical properties — density,
temperature ranges and diameter tolerance — are not published in that feed, so
they are read from the "Product Specifications" table on each product page.
"""

import re

from scripts.scraper.lib.Base import FilamentEntry, ScrapedProduct
from scripts.scraper.lib.http_client import HTTPSession, RateLimitedError, ScrapingError
from scripts.scraper.lib.materials import default_density, parse_material
from scripts.scraper.lib.parse import (
    parse_diameter,
    parse_number,
    parse_spec_table,
    parse_temp_range,
    parse_temperature,
    parse_weight_grams,
)
from scripts.scraper.lib.ShopifyBase import ShopifyScraperBase


class _123DScraper(ShopifyScraperBase):
    """Scraper for 123-3D (https://www.123-3d.co.uk).

    The storefront is Shopify, so the product catalogue comes from the base
    class's ``products.json`` reader and only the parts that are specific to
    this manufacturer — which products are filament, and where the physical
    properties are published — are implemented here.
    """

    manufacturer_name = "123-3D"
    base_url = "https://www.123-3d.co.uk"

    # The manufacturer's filament collection, filtered down to its own products
    # (the collection also lists accessories from other manufacturers).
    COLLECTION = "filament"
    shopify_vendor = "123-3D"

    def __init__(self, session: HTTPSession | None = None, verbose: bool = False) -> None:
        """Initialize the scraper.

        Args:
            session: A session to scrape through. Its own verbosity is left
                alone, since the caller may be sharing it.
            verbose: Name every URL fetched, and report each step.
        """
        super().__init__(session, verbose)
        # Instance variable for caching swatches per instance
        self._swatches: dict[str, tuple[str, str | list[str]]] | None = None

    # ------------------------------------------------------------------
    # Colour swatches
    # ------------------------------------------------------------------

    # The manufacturer publishes a colour swatch for every colour it sells, in
    # a stylesheet its product pages load. That sheet is the manufacturer's own
    # colour code, which is what the contributing guide asks for, so the colours
    # are read from there rather than carried in a table here.
    SWATCH_STYLESHEET_URL = "https://www.123-3d.co.uk/cdn/shop/t/7/assets/swatches.css"

    SWATCH_RULE_PATTERN = re.compile(r"((?:\[data-swatch[^]]*\]\s*,?\s*)+)\{([^}]*)\}")
    # The manufacturer's own HEX codes: 8-digit (#RRGGBBAA), 6-digit (#RRGGBB)
    # and 3-digit (#RGB). The alternatives are ordered longest first, and the
    # lookahead refuses a code that stops inside a longer run of hex digits:
    # Python's alternation is ordered and nothing anchors it here, so a 3-digit
    # alternative listed first would read "#1A1A1A" as "#1A1" and quietly drop
    # the rest.
    HEX_PATTERN = re.compile(r"#([0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})(?![0-9A-Fa-f])")
    SWATCH_COLOR_PATTERN = re.compile(r"--swatch-color\s*:\s*" + HEX_PATTERN.pattern)
    SWATCH_IMAGE_PATTERN = re.compile(r"--swatch-image\s*:\s*linear-gradient\(([^)]*)\)")
    SWATCH_KEY_PATTERN = re.compile(r"\[data-swatch\s*=\s*[\"']?([^\"'\]]+?)[\"']?\s*\]")

    # Two colours the stylesheet does not define under the name the catalog
    # uses. "Blonde beer" is spelled "blonde bear" in the sheet, and the
    # glow-in-the-dark TPU products carry no swatch markup at all; both take
    # the swatch the manufacturer publishes for the same colour elsewhere.
    COLOR_SWATCH_FALLBACKS = {
        "Blonde beer": "D9B877",
        "Glow in the Dark": "7FFF24",
    }

    # ------------------------------------------------------------------
    # Editorial attributes
    # ------------------------------------------------------------------

    # Attributes implied by a word in the product line or in a colour name.
    # The manufacturer names its product lines after what they do, so these are
    # read off the name rather than keyed by product handle: "Glow-in-the-Dark",
    # "Transparent", "Satin Rainbow", "Thermoactive" and "Chameleon" each say
    # what the filament is.
    NAME_ATTRIBUTES = {
        "glow": {"glow": True},
        "transparent": {"translucent": True},
        "clear": {"translucent": True},
        "rainbow": {"multi_color_direction": "longitudinal"},
        "chameleon": {"multi_color_direction": "longitudinal"},
        "thermoactive": {"multi_color_direction": "thermal"},
    }

    # Surface properties the manufacturer states about a filament, read from the
    # places it states them: a row of its specification table, the name it gives
    # the product, and — for a fibre — the material itself.
    #
    # They are deliberately not read off the product description. A description
    # is prose about the range rather than a statement about this filament, so
    # "also available in matte" would mark a glossy product as matte, and the
    # one word it happens to contain is not what the filament is.
    #
    # A "semi-matte" finish is not a matte one and a "low-gloss" one is not a
    # glossy one, so both qualifiers are excluded.
    SURFACE_PROPERTIES = {
        "fill": {"carbon fiber": r"carbon fib", "glass fiber": r"glass fib", "wood": r"\bwood\b"},
        "finish": {"matte": r"(?<!semi-)\bmatte?\b", "glossy": r"(?<!low-)\bgloss(?:y)?\b"},
        "pattern": {"marble": r"\bmarble\b", "sparkle": r"\bsparkle\b|\bglitter\b"},
    }

    # The fibre a material name says is in it. "PLA-CF10" is a filament with
    # carbon fiber in it, so reading that back out of the material restates
    # what the manufacturer published rather than guessing at it.
    MATERIAL_FILLS = {"CF": "carbon fiber", "GF": "glass fiber"}

    # ------------------------------------------------------------------
    # Specification table
    # ------------------------------------------------------------------

    def _fetch_product_specs(self, handle: str) -> dict[str, str] | None:
        """Read the "Product Specifications" table from a product page.

        Returns ``None`` when the page will not load, which the caller reads as
        "skip this product" rather than as an empty table. An entry written from
        half a page says nothing about the filament it is meant to be updating,
        and is worse than no entry at all: its colours and sizes would be
        recorded against specifications nobody read.

        A page that loads and publishes no table is an empty table, not a
        failure — the product is real, the manufacturer simply states nothing.

        A rate limit is raised rather than returned, so the run stops.
        """
        try:
            return parse_spec_table(self.fetch_product_html(handle))
        except RateLimitedError:
            # The site is asking us to stop, so the run stops rather than moving
            # on to the next product at the pace that earned the limit.
            raise
        except ScrapingError as e:
            print(f"  Warning: skipping {handle} - its page would not load: {e}")
            return None

    # ------------------------------------------------------------------
    # Product line
    # ------------------------------------------------------------------

    def _title_fragments(self, title: str, material_phrase: list[str]) -> list[str]:
        """Strip the manufacturer, material, sizes and the word "Filament"
        from a product title, leaving the product line and colour words."""
        text = title.strip()
        if text.upper().startswith(f"{self.shopify_vendor} "):
            text = text[len(self.shopify_vendor) + 1 :]
        text = re.sub(r"\bFilament\b", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"\d+(?:[.,]\d+)?\s*(?:mm|kg|kgs|g|m|metres?|meters?)\b", " ", text, flags=re.IGNORECASE)
        for word in material_phrase:
            # The trailing boundary is a lookahead rather than \b so that a
            # phrase ending in a joiner is still found: "\bPLA+\b" matches
            # nothing, because a plus is not a word character and so no
            # boundary follows it, which would leave "PLA+" in the product line.
            text = re.sub(rf"\b{re.escape(word)}(?![A-Za-z0-9])", " ", text, flags=re.IGNORECASE)
        return text.split()

    def _split_color_from_line(self, fragments: list[str]) -> tuple[str, str | None]:
        """Split title fragments into a product line and a colour name.

        The colour is the longest known colour name among the fragments and the
        product line is everything before it, so "Thermoactive Red" leaves
        "Thermoactive" behind and "Transparent Clear" leaves nothing.
        """
        joined = " ".join(fragments)
        for name in self._color_names():
            # The catalog may hyphenate a colour the manufacturer spaces
            # ("Glow in the Dark" vs "Glow-in-the-Dark"). The match is taken
            # from the title rather than from the stylesheet's spelling, since
            # the title is what the manufacturer wrote about this product.
            match = re.search(r"\b" + re.escape(name).replace(r"\ ", r"[-\s]") + r"\b", joined, re.IGNORECASE)
            if match:
                start = len(joined[: match.start()].split())
                return " ".join(fragments[:start]), match.group(0)
        return joined, None

    @staticmethod
    def _title_case(text: str) -> str:
        """Upper-case the first letter of every word, leaving acronyms alone."""
        return re.sub(
            r"[A-Za-z]+",
            lambda word: (
                word.group(0)
                if word.group(0).isupper()
                else (word.group(0)[:1].upper() + word.group(0)[1:].lower()) if word.group(0) else ""
            ),
            text,
        )

    def _format_color_name(self, raw: str) -> str:
        """Format a manufacturer colour name for the catalog.

        "Dark grey" becomes "Dark Grey". The swatch says how many colours the
        name covers: a name the manufacturer publishes as one colour keeps its
        spelling, so "Rose gold" is "Rose Gold", while a name published as a
        gradient covers several, and they are joined the way the catalog writes
        a multi-colour name, so "Red / green" becomes "Red/Green".
        """
        if isinstance(self._color_swatch(raw), list):
            return "/".join(self._title_case(segment.strip()) for segment in raw.split("/"))
        return self._title_case(raw.strip())

    def _name_attributes(self, text: str) -> dict:
        """Return the attributes implied by the words in a product line or a colour name."""
        lowered = (text or "").lower()
        attributes: dict = {}
        for word, implied in self.NAME_ATTRIBUTES.items():
            if word in lowered:
                attributes.update(implied)
        return attributes

    @staticmethod
    def _spec_value(specs: dict[str, str], field: str) -> str:
        """Read a specification row named after a field, empty when there is none.

        The label has to name the field rather than merely contain it, so a
        manufacturer's "Filament Diameter" is not read as a "diameter"
        specification of the surface.
        """
        for label, value in (specs or {}).items():
            if label.strip().casefold() == field:
                return (value or "").strip()
        return ""

    def _surface_properties(self, product_line: str, specs: dict[str, str], material: str) -> dict:
        """Return the surface properties the manufacturer states about a product.

        Each field takes the first value the manufacturer states for it, since
        the catalog records one per filament. The specification table is read
        first because a row named after the field is an explicit statement about
        the filament; the name the manufacturer gives the product is next; and a
        fibre named in the material is last, as a restatement of what the
        manufacturer already said.
        """
        properties: dict = {}
        for field, values in self.SURFACE_PROPERTIES.items():
            stated = self._spec_value(specs, field) or product_line or ""
            for value, pattern in values.items():
                if re.search(pattern, stated, re.IGNORECASE):
                    properties[field] = value
                    break
            if field not in properties and field == "fill":
                fibre = self._material_fill(material)
                if fibre:
                    properties[field] = fibre
        return properties

    @classmethod
    def _material_fill(cls, material: str) -> str | None:
        """The fibre a material name says is in it, if it names one."""
        for modifier, fill in cls.MATERIAL_FILLS.items():
            if re.search(rf"[-+]{modifier}\d*\b", material or ""):
                return fill
        return None

    def _color_swatch(self, name: str) -> str | list[str] | None:
        """Look up the swatch the manufacturer publishes for a colour name.

        The name is the one the manufacturer writes in its own product option,
        which is how the stylesheet is keyed.
        """
        swatch = self._load_swatches().get(name.strip().casefold())
        # Safely return the swatch value if the tuple has at least 2 elements
        return swatch[1] if swatch and len(swatch) >= 2 else None

    def _load_swatches(self) -> dict[str, tuple[str, str | list[str]]]:
        """Read the manufacturer's colour swatches from its stylesheet.

        Returns a mapping from a lower-cased colour name to the name as the
        manufacturer writes it and its swatch: one HEX where the name is a
        single colour, and a list of them where the name is a gradient of
        several. The result is read once and kept for the rest of the run.

        A stylesheet that cannot be read is an error rather than a short result.
        The catalog takes a swatch on every color, so a run with no stylesheet
        has nothing it could write, and failing here says so once instead of
        leaving every color the run finds without a swatch.
        """
        if self._swatches is not None:
            return self._swatches

        stylesheet = self.session.get(self.SWATCH_STYLESHEET_URL)

        swatches: dict[str, tuple[str, str | list[str]]] = {
            name.casefold(): (name, hex) for name, hex in self.COLOR_SWATCH_FALLBACKS.items()
        }
        for selectors, declaration in self.SWATCH_RULE_PATTERN.findall(stylesheet):
            swatch = self._parse_swatch(declaration)
            if not swatch:
                continue
            # One declaration can serve several spellings of the same colour,
            # so each selector it is written against is recorded.
            for key in self.SWATCH_KEY_PATTERN.findall(selectors):
                swatches[key.strip().casefold()] = (key.strip(), swatch)

        self._swatches = swatches
        return swatches

    @staticmethod
    def _expand_hex(digits: str) -> str:
        """Spell a 3-digit HEX the way the catalog records it.

        ``#1A1`` and ``#1A1A1A`` are the same colour in CSS, so this is a
        spelling of a value the manufacturer published, not a value of our own:
        the catalog takes six or eight digits and nothing shorter.
        """
        digits = digits.upper()
        return digits if len(digits) > 3 else "".join(digit * 2 for digit in digits)

    @staticmethod
    def _parse_swatch(declaration: str) -> str | list[str] | None:
        """Read one swatch declaration into a HEX, or a list of them."""
        single = _123DScraper.SWATCH_COLOR_PATTERN.search(declaration)
        if single:
            return _123DScraper._expand_hex(single.group(1))

        gradient = _123DScraper.SWATCH_IMAGE_PATTERN.search(declaration)
        if gradient:
            # A gradient repeats each colour as it stops, so the same HEX
            # appears twice per band; keep each colour once, in order.
            colours: list[str] = []
            for digit in _123DScraper.HEX_PATTERN.findall(gradient.group(1)):
                hex_code = _123DScraper._expand_hex(digit)
                if hex_code not in colours:
                    colours.append(hex_code)
            # Several swatches are recorded as an array of at least two, so a
            # gradient that turns out to be one color is that color alone.
            if not colours:
                return None
            return colours[0] if len(colours) == 1 else colours

        return None

    def _color_names(self) -> list[str]:
        """Every colour name the manufacturer publishes, longest first.

        The longest name is checked first so that a compound colour wins over
        one of the names inside it, and the name is not cut short.
        """
        return sorted((name.casefold() for name in self._load_swatches()), key=len, reverse=True)

    # ------------------------------------------------------------------
    # Catalog
    # ------------------------------------------------------------------

    def scrape_catalog(self) -> list[ScrapedProduct]:
        """Scrape all products from 123-3D filament catalog using Shopify API.

        Uses the Shopify products feed to fetch product data, then reads the
        physical properties of each product from its own page.

        A product that cannot be read is reported and left out. An error that
        stops the catalog itself from being read is raised rather than returned
        as a short list: the runner merges whatever it is handed into the
        catalog, so a failed run has to fail instead of passing for a successful
        one that found nothing.
        """
        candidates = [product for product in self.iter_products(self.COLLECTION) if self._is_filament(product)]
        print(f"  Fetched {len(candidates)} filament products")

        # The swatches are read before the products, so a stylesheet that cannot
        # be fetched stops the run here rather than once per product.
        self._load_swatches()

        products: list[ScrapedProduct] = []

        # The specification table lives on the product page, not in the feed
        for product in candidates:
            handle = product.get("handle", "")
            self.log(f"  - Reading {product.get('title', handle)}")
            specs = self._fetch_product_specs(handle)
            if specs is None:
                # The page would not load, so there are no specifications to
                # read and nothing here says what the filament is like.
                continue
            scraped_product = self._parse_product(product, specs)
            if scraped_product:
                products.append(scraped_product)

        if candidates and not products:
            raise ScrapingError(f"Could not read any of the {len(candidates)} filament products")

        return products

    @staticmethod
    def _is_filament(product: dict) -> bool:
        """Return False for products that aren't a spool of filament."""
        product_type = (product.get("product_type") or "").lower()
        if "bundle" in product_type or "pen" in product_type:
            return False
        # The catalog sometimes has pellets with no product type
        return "pellet" not in (product.get("title") or "").lower()

    def _parse_product(self, product: dict, specs: dict[str, str]) -> ScrapedProduct | None:
        """Parse a single product from the Shopify API response."""
        try:
            handle = product.get("handle", "")
            title = product.get("title", "")
            if not title:
                return None

            # Not every product publishes a material in its specification table;
            # those that don't name it in the title instead.
            material, material_phrase, recycled = parse_material(specs.get("Material") or title)
            if material is None:
                # Neither the table nor the title says what the plastic is.
                # Recording a guess would put a material in the catalog that the
                # manufacturer never stated, so the product is left out.
                print(f"  Warning: skipped {title!r} - it publishes no material")
                return None
            fragments = self._title_fragments(title, material_phrase)

            # The feed describes its variant options by name, so read them by
            # name rather than assuming a position.
            positions = self.option_positions(product)

            # A product that publishes its colours as options keeps its whole
            # title as the product line; one that does not names the colour in
            # the title instead.
            product_line, title_color = (
                (" ".join(fragments), None) if "colour" in positions else self._split_color_from_line(fragments)
            )

            # A recycled grade reads as the plastic behind it and its "r" is
            # stripped from the title with the material, so without this a
            # recycled black would fold into a regular one. The catalog keeps the
            # two apart with a name like "Recycled {color_name}".
            if recycled:
                product_line = " ".join(part for part in ("Recycled", product_line) if part)

            variants = []
            swatches: dict[str, str | list[str]] = {}
            for variant in product.get("variants", []):
                # The colour is an option value where the product publishes one,
                # and the colour words in the title where it does not. The
                # stylesheet is keyed by the manufacturer's own wording, so the
                # swatch is read against that wording rather than the formatted
                # name the catalog records.
                option_color = self.option_value(variant, positions, "colour")
                if option_color and option_color.lower() != "default title":
                    color = self._format_color_name(option_color)
                    published = option_color
                else:
                    color, published = title_color or "", title_color or ""
                if not color:
                    continue

                swatches.setdefault(color, self._color_swatch(published))

                weight = parse_weight_grams(self.option_value(variant, positions, "amount"))
                if weight is None:
                    weight = parse_weight_grams(specs.get("Amount", "")) or parse_weight_grams(title)

                diameter = parse_diameter(self.option_value(variant, positions, "filament diameter"))
                if diameter is None:
                    diameter = parse_diameter(specs.get("Filament Diameter", "")) or parse_diameter(title)

                variants.append(
                    {
                        "color": color,
                        "weight": weight,
                        "diameter": diameter,
                        "sku": variant.get("sku") or None,
                    }
                )

            if not variants:
                return None

            colors = []
            seen = set()
            for variant in variants:
                if variant["color"].lower() in seen:
                    continue
                seen.add(variant["color"].lower())
                color = {"name": variant["color"]}
                if swatches.get(variant["color"]):
                    color["hex"] = swatches[variant["color"]]
                color.update(self._name_attributes(variant["color"]))
                if variant["sku"]:
                    color["sku"] = [variant["sku"]]
                colors.append(color)

            return ScrapedProduct(
                product_name=title,
                handle=handle,
                product_url=self.product_url(handle),
                material=material,
                product_line=product_line,
                variants=variants,
                available_weights=sorted({v["weight"] for v in variants if v["weight"] is not None}),
                available_diameters=sorted({v["diameter"] for v in variants if v["diameter"] is not None}),
                colors=colors,
                stock_status=(
                    "in_stock" if any(v.get("available") for v in product.get("variants", [])) else "out_of_stock"
                ),
                manufacturer_sku=next((v.get("sku") for v in product.get("variants", []) if v.get("sku")), None),
                body_html=product.get("body_html", ""),
                specs=specs,
            )

        except Exception as e:
            print(f"Warning: Failed to parse product {product.get('id', 'unknown')}: {e}")
            return None

    # ------------------------------------------------------------------
    # Filament entries
    # ------------------------------------------------------------------

    def expand_to_filament_entries(self, products: list[ScrapedProduct]) -> list[FilamentEntry]:
        """Convert scraped products to SpoolmanDB filament entries.

        Everything that shares a material, name, weight and diameter belongs in
        one entry, so the manufacturer's own product splits — a glow-in-the-dark
        TPU sold beside the plain one, a transparent PETG beside the ordinary
        one — collapse back into a single entry holding every colour.
        """
        groups: dict[tuple, dict] = {}

        for product in products:
            specs = product.get("specs") or {}
            # The swatches were resolved while the product was parsed, against
            # the manufacturer's own wording; read them back from there.
            swatches = {color["name"]: color.get("hex") for color in product.get("colors", [])}
            material = product["material"]
            product_line = product.get("product_line") or ""
            name_pattern = f"{product_line} {{color_name}}" if product_line else "{color_name}"

            density = parse_number(specs.get("Density", ""))
            # The tolerance is published as "+/- 0.05 mm", so the number is the
            # same reading as any other specification value.
            tolerance = parse_number(specs.get("Max Deviation", ""))
            extruder_temp_range = parse_temp_range(specs.get("Nozzle Temp Range", ""))
            bed_temp_range = parse_temp_range(specs.get("Heated Bed Temp", ""))
            bed_temp = None if bed_temp_range else parse_temperature(specs.get("Heated Bed Temp", ""))
            # The attributes the product line's own name implies, plus whichever
            # surface properties the manufacturer states about the product.
            attributes = {
                **self._name_attributes(product_line),
                **self._surface_properties(product_line, specs, material),
            }

            for variant in product.get("variants", []):
                if variant["weight"] is None or variant["diameter"] is None:
                    continue

                key = (material, name_pattern, variant["weight"], variant["diameter"])
                group = groups.setdefault(
                    key,
                    {
                        "colors": [],
                        "seen": set(),
                        "density": density,
                        "tolerance": tolerance,
                        "extruder_temp_range": extruder_temp_range,
                        "bed_temp_range": bed_temp_range,
                        "bed_temp": bed_temp,
                        "attributes": dict(attributes),
                    },
                )

                # A product that publishes less than its neighbours contributes
                # nothing rather than blanking out what the others found.
                for field, value in (
                    ("density", density),
                    ("tolerance", tolerance),
                    ("extruder_temp_range", extruder_temp_range),
                    ("bed_temp_range", bed_temp_range),
                    ("bed_temp", bed_temp),
                ):
                    if group[field] is None and value is not None:
                        group[field] = value
                for field, value in attributes.items():
                    group["attributes"].setdefault(field, value)

                name = variant["color"]
                if name.lower() in group["seen"]:
                    continue
                group["seen"].add(name.lower())

                color = {"name": name}
                if swatches.get(name):
                    color["hex"] = swatches[name]
                color.update(self._name_attributes(name))
                if variant["sku"]:
                    color["sku"] = [variant["sku"]]
                group["colors"].append(color)

        entries: list[FilamentEntry] = []
        for (material, name_pattern, weight, diameter), group in groups.items():
            entries.append(
                {
                    "name": name_pattern,
                    "material": material,
                    # A density the manufacturer does not publish comes from
                    # materials.json, as CONTRIBUTING.md asks for. It is not
                    # borrowed from another product of the same material: that
                    # would put a number in the catalog the manufacturer never
                    # published for this filament, however plausible it looks.
                    "density": group["density"] or default_density(material),
                    # The spool type is read off the manufacturer's own product
                    # photographs rather than assumed. 123-3D ships its filament
                    # on a plastic spool:
                    # https://www.123-3d.co.uk/collections/filament/products/123-3d-pla
                    # https://www.123-3d.co.uk/cdn/shop/files/DHM00001_01.jpg?v=1786078223&width=1214
                    "weights": [{"weight": weight, "spool_type": "plastic"}],
                    "diameters": [diameter],
                    "colors": group["colors"],
                    "tolerance": group["tolerance"],
                    "extruder_temp_range": group["extruder_temp_range"],
                    "bed_temp_range": group["bed_temp_range"],
                    "bed_temp": group["bed_temp"],
                    **group["attributes"],
                }
            )

        return entries


# Export the scraper class
Scraper = _123DScraper
