"""123-3D scraper for filament data.

Product data (titles, variants, SKUs, colours, diameters and weights) comes from
123-3D's Shopify ``products.json`` feed. The physical properties — density,
temperature ranges and diameter tolerance — are not published in that feed, so
they are read from the "Product Specifications" table on each product page.
"""

import json
import re

# Import from lib (helper modules)
from scripts.scraper.lib.http_client import HTTPSession, ScrapingError, normalize_url
from scripts.scraper.lib.path import ROOT

# Import from scrapers package (types defined here to avoid circular imports)
from scripts.scraper.scrapers import BaseScraper, FilamentEntry, ScrapedProduct


class _123DScraper(BaseScraper):
    """Scraper for 123-3D (https://www.123-3d.co.uk).

    Uses the Shopify Storefront API to scrape product data.
    """

    manufacturer_name = "123-3D"
    base_url = "https://www.123-3d.co.uk"

    # API endpoints
    COLLECTION_PRODUCTS_URL = "https://www.123-3d.co.uk/collections/filament/products.json"
    VENDOR_NAME = "123-3D"

    # 123-3D is a UK manufacturer and every filament it sells is made there.
    COUNTRY_OF_ORIGIN = "GB"

    # Base materials. The longest names come first so that "PCTG" is not read
    # as "PETG" and "PA12" as "PA".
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

    # The "Product Specifications" table on a product page.
    SPEC_TABLE_PATTERN = re.compile(r"(?s)<table[^>]*>(.*?)</table>")
    SPEC_ROW_PATTERN = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
    SPEC_CELL_PATTERN = re.compile(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>")
    SPEC_TAG_PATTERN = re.compile(r"(?s)<[^>]+>")

    def __init__(self):
        """Initialize the scraper."""
        self.session = HTTPSession()
        self._swatches: dict[str, tuple[str, str | list[str]]] | None = None
        self._densities: dict[str, float] | None = None

    # The manufacturer publishes a colour swatch for every colour it sells, in
    # a stylesheet its product pages load. That sheet is the manufacturer's own
    # colour code, which is what the contributing guide asks for, so the colours
    # are read from there rather than carried in a table here.
    SWATCH_STYLESHEET_URL = "https://www.123-3d.co.uk/cdn/shop/t/7/assets/swatches.css"

    SWATCH_RULE_PATTERN = re.compile(r"((?:\[data-swatch[^]]*\]\s*,?\s*)+)\{([^}]*)\}")
    SWATCH_COLOR_PATTERN = re.compile(r"--swatch-color\s*:\s*#([0-9A-Fa-f]{6})")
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

    # Surface properties the manufacturer states in its product descriptions
    # rather than in the specification table, which has no row for any of them.
    # The contributing guide asks for `finish` only where the manufacturer
    # states it, so each value is matched against the product's own words.
    # A "semi-matte" finish is not a matte one, so the qualifier is excluded;
    # "low-gloss" describes a matte finish and is kept away from `glossy`.
    SURFACE_PROPERTIES = {
        "fill": {"carbon fiber": r"carbon fib", "glass fiber": r"glass fib", "wood": r"\bwood\b"},
        "finish": {"matte": r"(?<!semi-)\bmatte\b|non-reflective", "glossy": r"\bglossy\b|gloss finish"},
        "pattern": {"marble": r"\bmarble\b|natural stone", "sparkle": r"\bsparkle\b|\bglitter\b"},
    }

    # ------------------------------------------------------------------
    # Specification table
    # ------------------------------------------------------------------

    def _fetch_product_specs(self, handle: str) -> dict[str, str]:
        """Read the "Product Specifications" table from a product page.

        Returns a mapping of label to value, empty when the page cannot be
        fetched or publishes no table.
        """
        url = normalize_url(self.base_url, f"/products/{handle}")
        try:
            html = self.session.get(url)
        except ScrapingError as e:
            print(f"  Warning: could not fetch specifications for {handle}: {e}")
            return {}

        specs: dict[str, str] = {}
        for table in self.SPEC_TABLE_PATTERN.finditer(html):
            for row in self.SPEC_ROW_PATTERN.finditer(table.group(1)):
                cells = [
                    re.sub(r"\s+", " ", self.SPEC_TAG_PATTERN.sub("", cell)).strip()
                    for cell in self.SPEC_CELL_PATTERN.findall(row.group(1))
                ]
                if len(cells) >= 2 and cells[0]:
                    specs.setdefault(cells[0], cells[1])
        return specs

    @staticmethod
    def _parse_number(value: str) -> float | None:
        """Read the first number out of a specification value."""
        match = re.search(r"\d+(?:\.\d+)?", value or "")
        return float(match.group(0)) if match else None

    @staticmethod
    def _parse_weight_grams(value: str) -> float | None:
        """Read a filament weight out of a string such as "2.3 kg" or "500g"."""
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*(kg|kgs|kilograms?|g|grams?)\b", value or "", re.IGNORECASE)
        if not match:
            return None
        weight = float(match.group(1).replace(",", "."))
        return weight * 1000 if match.group(2).lower().startswith("k") else weight

    @staticmethod
    def _parse_diameter(value: str) -> float | None:
        """Read a filament diameter out of a string such as "2.85 mm"."""
        match = re.search(r"(\d+(?:\.\d+)?)\s*mm\b", value or "", re.IGNORECASE)
        if match:
            return float(match.group(1))
        # The specification table publishes a bare number ("1.75").
        if re.fullmatch(r"\d+(?:\.\d+)?", (value or "").strip()):
            return float(value.strip())
        return None

    @staticmethod
    def _parse_temp_range(value: str) -> list[int] | None:
        """Read a temperature range out of a string such as "190 - 220 °C"."""
        match = re.search(r"(\d+)\s*[-–]\s*(\d+)", value or "")
        return [int(match.group(1)), int(match.group(2))] if match else None

    @staticmethod
    def _parse_single_temp(value: str) -> int | None:
        """Read a single temperature out of a string such as "110 °C"."""
        match = re.search(r"(\d+)", value or "")
        return int(match.group(1)) if match else None

    # ------------------------------------------------------------------
    # Material and product line
    # ------------------------------------------------------------------

    def _parse_material(self, spec_material: str) -> tuple[str, list[str]]:
        """Determine the material and the words that name it.

        The published material is the plastic plus any additive that is part of
        the material — a fibre, a flame-retardant grade or a shore hardness.
        Anything else ("Satin", "Pro", "FR V0") is a product line.

        Returns the material and the words that should be removed from the
        product title to leave the product line behind.
        """
        tokens = re.findall(r"[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)*", (spec_material or "").strip())

        # A blend is its own material, and whatever follows it is a product line.
        for token in tokens:
            if token.upper() in self.BLEND_MATERIALS:
                return self.BLEND_MATERIALS[token.upper()], [token]

        material: str | None = None
        phrase: list[str] = []
        for token in tokens:
            upper = token.upper()
            if material is None:
                # "ASA-FR" names the base and the additive in a single word
                base, separator, suffix = token.partition("-")
                if base.upper() in self.BASE_MATERIALS:
                    material = base.upper()
                    phrase.append(token)
                    if separator and suffix.upper() in self.PLUS_MODIFIERS:
                        material += f"+{suffix.upper()}"
                    continue
                if upper in self.BASE_MATERIALS:
                    material = upper
                    phrase.append(token)
                continue

            if self.MODIFIER_PATTERN.match(upper):
                joiner = "+" if upper.startswith(self.PLUS_MODIFIERS) else "-"
                material += joiner + upper
                phrase.append(token)

        return material or "PLA", phrase

    def _title_fragments(self, title: str, material_phrase: list[str]) -> list[str]:
        """Strip the manufacturer, material, sizes and the word "Filament"
        from a product title, leaving the product line and colour words."""
        text = title.strip()
        if text.upper().startswith(f"{self.VENDOR_NAME} "):
            text = text[len(self.VENDOR_NAME) + 1 :]
        text = re.sub(r"\bFilament\b", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"\d+(?:[.,]\d+)?\s*(?:mm|kg|kgs|g|m|metres?|meters?)\b", " ", text, flags=re.IGNORECASE)
        for word in material_phrase:
            text = re.sub(rf"\b{re.escape(word)}\b", " ", text, flags=re.IGNORECASE)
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
                word.group(0) if word.group(0).isupper() else word.group(0)[:1].upper() + word.group(0)[1:].lower()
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

    def _surface_properties(self, description: str) -> dict:
        """Return the surface properties stated in a product description.

        Each field takes the first value the manufacturer's words match, since
        the catalog records one per filament.
        """
        properties: dict = {}
        for field, values in self.SURFACE_PROPERTIES.items():
            for value, pattern in values.items():
                if re.search(pattern, description or "", re.IGNORECASE):
                    properties[field] = value
                    break
        return properties

    def _color_swatch(self, name: str) -> str | list[str] | None:
        """Look up the swatch the manufacturer publishes for a colour name.

        The name is the one the manufacturer writes in its own product option,
        which is how the stylesheet is keyed.
        """
        swatch = self._load_swatches().get(name.strip().casefold())
        return swatch[1] if swatch else None

    def _load_swatches(self) -> dict[str, tuple[str, str | list[str]]]:
        """Read the manufacturer's colour swatches from its stylesheet.

        Returns a mapping from a lower-cased colour name to the name as the
        manufacturer writes it and its swatch: one HEX where the name is a
        single colour, and a list of them where the name is a gradient of
        several. The colors the stylesheet does not define are carried through
        from the catalog.
        """
        if self._swatches is not None:
            return self._swatches

        swatches: dict[str, tuple[str, str | list[str]]] = {
            name.casefold(): (name, hex) for name, hex in self.COLOR_SWATCH_FALLBACKS.items()
        }
        try:
            stylesheet = self.session.get(self.SWATCH_STYLESHEET_URL)
        except ScrapingError as e:
            print(f"  Warning: could not fetch the colour stylesheet: {e}")
            self._swatches = swatches
            return swatches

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
    def _parse_swatch(declaration: str) -> str | list[str] | None:
        """Read one swatch declaration into a HEX, or a list of them."""
        single = _123DScraper.SWATCH_COLOR_PATTERN.search(declaration)
        if single:
            return single.group(1).upper()

        gradient = _123DScraper.SWATCH_IMAGE_PATTERN.search(declaration)
        if gradient:
            # A gradient repeats each colour as it stops, so the same HEX
            # appears twice per band; keep each colour once, in order.
            colours: list[str] = []
            for digit in re.findall(r"#([0-9A-Fa-f]{6})", gradient.group(1)):
                if digit.upper() not in colours:
                    colours.append(digit.upper())
            return colours or None

        return None

    def _color_names(self) -> list[str]:
        """Every colour name the manufacturer publishes, longest first.

        The longest name is checked first so that a compound colour wins over
        one of the names inside it, and the name is not cut short.
        """
        return sorted((name.casefold() for name in self._load_swatches()), key=len, reverse=True)

    def _default_densities(self) -> dict[str, float]:
        """Read the default densities from materials.json.

        Used when the manufacturer does not publish a density, as the
        contributing guide asks for. The file is read once per run.
        """
        if self._densities is not None:
            return self._densities

        try:
            with (ROOT / "materials.json").open("r", encoding="utf-8") as f:
                materials = json.load(f)
        except (OSError, ValueError):
            self._densities = {}
            return self._densities

        self._densities = {
            entry["material"]: entry["density"] for entry in materials if "material" in entry and "density" in entry
        }
        return self._densities

    def _default_density(self, material: str) -> float | None:
        """Look up a material's default density in materials.json.

        A blend or an additive grade falls back to the density of the plastic
        it is made from, so "PLA-CF10" is covered by "PLA".
        """
        densities = self._default_densities()
        for candidate in (material, re.split(r"[-+]", material)[0]):
            if candidate in densities:
                return densities[candidate]
        return None

    # ------------------------------------------------------------------
    # Catalog
    # ------------------------------------------------------------------

    def scrape_catalog(self) -> list[ScrapedProduct]:
        """Scrape all products from 123-3D filament catalog using Shopify API.

        Uses the Shopify Storefront API endpoint to fetch product data, then
        reads the physical properties of each product from its own page.

        Returns empty list if products cannot be scraped.
        """
        products: list[ScrapedProduct] = []

        try:
            # Fetch all products from the filament collection and filter by vendor locally
            # (the API's vendor query parameter doesn't work correctly)
            candidates: list[dict] = []
            page = 1
            while True:
                url = f"{self.COLLECTION_PRODUCTS_URL}?page={page}&limit=50"
                print(f"Fetching page {page}: {url}...")

                data = self.session.get_json(url)
                products_list = data.get("products", [])

                # An empty page means we've reached the end of the catalog
                if not products_list:
                    break

                candidates.extend(
                    product
                    for product in products_list
                    if product.get("vendor", "").lower() == self.VENDOR_NAME.lower() and self._is_filament(product)
                )

                print(f"  Fetched {len(products_list)} products ({len(candidates)} filament products so far)")

                # A partial page (fewer than the limit) is always the last page
                if len(products_list) < 50:
                    break

                page += 1

            # The specification table lives on the product page, not in the feed
            for product in candidates:
                specs = self._fetch_product_specs(product.get("handle", ""))
                scraped_product = self._parse_product(product, specs)
                if scraped_product:
                    products.append(scraped_product)

        except ScrapingError as e:
            print(f"Error fetching catalog: {e}")
        except Exception as e:
            print(f"Error during scraping: {e}")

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
            material, material_phrase = self._parse_material(specs.get("Material") or title)
            fragments = self._title_fragments(title, material_phrase)

            # The feed describes its variant options by name, so read them by
            # name rather than assuming a position.
            option_positions = {
                (option.get("name") or "").lower(): option.get("position") for option in product.get("options", [])
            }
            color_position = option_positions.get("colour")
            diameter_position = option_positions.get("filament diameter")
            weight_position = option_positions.get("amount")

            # A product that publishes its colours as options keeps its whole
            # title as the product line; one that does not names the colour in
            # the title instead.
            product_line, title_color = (
                (" ".join(fragments), None) if color_position else self._split_color_from_line(fragments)
            )

            variants = []
            swatches: dict[str, str | list[str]] = {}
            for variant in product.get("variants", []):
                # The colour is an option value where the product publishes one,
                # and the colour words in the title where it does not. The
                # stylesheet is keyed by the manufacturer's own wording, so the
                # swatch is read against that wording rather than the formatted
                # name the catalog records.
                option_color = variant.get(f"option{color_position}", "") if color_position else ""
                if option_color and option_color.lower() != "default title":
                    color = self._format_color_name(option_color)
                    published = option_color
                else:
                    color, published = title_color or "", title_color or ""
                if not color:
                    continue

                swatches.setdefault(color, self._color_swatch(published))

                weight = None
                if weight_position:
                    weight = self._parse_weight_grams(variant.get(f"option{weight_position}", ""))
                if weight is None:
                    weight = self._parse_weight_grams(specs.get("Amount", "")) or self._parse_weight_grams(title)

                diameter = None
                if diameter_position:
                    diameter = self._parse_diameter(variant.get(f"option{diameter_position}", ""))
                if diameter is None:
                    diameter = self._parse_diameter(specs.get("Filament Diameter", "")) or self._parse_diameter(title)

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
                product_url=normalize_url(self.base_url, f"/products/{handle}"),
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

    def expand_to_filament_entries(
        self, products: list[ScrapedProduct], existing_filaments: list[dict] | None = None
    ) -> list[FilamentEntry]:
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

            density = self._parse_number(specs.get("Density", ""))
            # The tolerance is published as "+/- 0.05 mm", so the number is the
            # same reading as any other specification value.
            tolerance = self._parse_number(specs.get("Max Deviation", ""))
            extruder_temp_range = self._parse_temp_range(specs.get("Nozzle Temp Range", ""))
            bed_temp_range = self._parse_temp_range(specs.get("Heated Bed Temp", ""))
            bed_temp = None if bed_temp_range else self._parse_single_temp(specs.get("Heated Bed Temp", ""))
            # The attributes the product line's own name implies, plus whichever
            # surface properties the description states.
            attributes = {
                **self._name_attributes(product_line),
                **self._surface_properties(product.get("body_html", "")),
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

        # A product that does not publish a density is covered by whatever the
        # manufacturer publishes for the same material elsewhere in the catalog;
        # materials.json is the last resort.
        published_densities: dict[str, float] = {}
        for product in products:
            density = self._parse_number((product.get("specs") or {}).get("Density", ""))
            if density is not None:
                published_densities.setdefault(product["material"], density)

        entries: list[FilamentEntry] = []
        for (material, name_pattern, weight, diameter), group in groups.items():
            entries.append(
                {
                    "name": name_pattern,
                    "material": material,
                    "density": group["density"] or published_densities.get(material) or self._default_density(material),
                    "weights": [{"weight": weight, "spool_type": "plastic"}],
                    "diameters": [diameter],
                    "colors": group["colors"],
                    "tolerance": group["tolerance"],
                    "extruder_temp_range": group["extruder_temp_range"],
                    "bed_temp_range": group["bed_temp_range"],
                    "bed_temp": group["bed_temp"],
                    "country_of_origin": self.COUNTRY_OF_ORIGIN,
                    **group["attributes"],
                }
            )

        return entries


# Export the scraper class
Scraper = _123DScraper
