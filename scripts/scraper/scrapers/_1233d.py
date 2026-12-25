"""123-3D scraper for filament data.

This scraper demonstrates the framework by scraping data from 123-3D's website.
"""

import re

# Import from lib (helper modules)
from scripts.scraper.lib.http_client import HTTPSession, ScrapingError, normalize_url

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

    # Material name mappings from website to SpoolmanDB format
    # Order matters - materials mentioned first in description should be checked first
    # to avoid false matches (e.g., "pla" matching inside "PLA and PHA")
    # Compound materials should come before base materials (PC-ABS before ABS)
    # Note: PLA, PETG, ABS, TPU are intentionally NOT here - they are in
    # BASE_MATERIALS / DESC_MATERIALS to allow compound materials like
    # PLA-CF10 and PLA-FR to match first
    MATERIAL_MAPPINGS = {
        "pc-abs": "PC+ABS",
        "pc/abs": "PC+ABS",
        "pc+abs": "PC+ABS",
        "asa": "ASA",
        "petg": "PETG",
        "abs": "ABS",
        "tpu": "TPU",
        "pa12 cf15": "PA12-CF15",
        "pa6 cf15": "PA6-CF15",
        "pa12-cf15": "PA12-CF15",
        "pa6-cf15": "PA6-CF15",
        "pa12 cf": "PA12-CF",
        "pa6 cf": "PA6-CF",
        "pa12-cf": "PA12-CF",
        "pa6-cf": "PA6-CF",
        "pa12": "PA12",
        "pa6": "PA6",
        "polycarbonate": "PC",
        "pc": "PC",
        "hips": "HIPS",
        "pet": "PET",
        "pmma": "PMMA",
        "blends": "Blend",
        "ecopla": "ePLA",
        "biopla": "BioPLA",
        "carbon fiber": "Carbon Fiber",
        "cf": "CF",
        "glass fiber": "Glass Fiber",
        "gf": "GF",
        "wood": "Wood",
        "metal": "Metal",
        "copper": "Copper",
        "bronze": "Bronze",
        "steel": "Steel",
        "uv resin": "UV Resin",
        "resin": "Resin",
    }

    # Compound materials checked first in the product name, before base materials,
    # to avoid false matches (e.g., "PLA" matching inside "PLA CF10").
    # Order matters: more specific compounds first.
    COMPOUND_MATERIALS = [
        "PLA+PHA",
        "PLA-PHA",
        "PLA-C",
        "PLA-CF",
        "PLA-CF10",
        "PLA-FR",
        "PETG-C",
        "ABS-CF",
        "ASA-CF",
        "PA6-CF",
        "PA6-GF",
        "PC+ABS",
        "PC-ABS",
        "PC/ABS",
    ]

    # Base materials checked in the product name after compounds and mappings
    BASE_MATERIALS = [
        "PLA",
        "PETG",
        "ABS",
        "TPU",
        "ASA",
        "PC",
        "PA6",
        "PA12",
        "HIPS",
        "PET",
        "PMMA",
        "ePLA",
    ]

    # Materials checked in the product description (less reliable than the name).
    # Order matters: ABS is last to avoid false matches when HIPS is described
    # as a "support material for ABS prints".
    DESC_MATERIALS = [
        "PLA+PHA",
        "PLA-PHA",
        "PLA-C",
        "PLA-CF",
        "PLA-CF10",
        "PLA-FR",
        "PETG-C",
        "ABS-CF",
        "ASA-CF",
        "PA6-CF",
        "PA6-GF",
        "PC-ABS",
        "PC/ABS",
        "HIPS",
        "ASA",
        "TPU",
        "PA6-CF15",
        "PA12-CF15",
        "PA6",
        "PA12",
        "PC",
        "PET",
        "PMMA",
        "ePLA",
        "PLA",
        "PETG",
        "ABS",
    ]

    # Weight patterns to identify weight from product names/strings
    # Supports both integer and decimal weights (e.g., "0.5kg", "1.5kg", "250g")
    WEIGHT_PATTERNS = [
        r"(\d+(?:\.\d+)?)\s*g\b",
        r"(\d+(?:\.\d+)?)\s*gram",
        r"(\d+(?:\.\d+)?)\s*kg\b",
        r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*g",  # e.g., "2 x 250g"
    ]

    # Pattern to extract Shore hardness from product name
    # Matches patterns like "85A", "98A" after "TPU" (e.g., "TPU 85A", "TPU-85A")
    SHORE_PATTERN = r"TPU[-\s](\d+[AD])"

    def __init__(self):
        """Initialize the scraper."""
        self.session = HTTPSession()

    def _match_material_word(self, text: str, material: str) -> bool:
        """Return True if `material` appears in `text` as a whole word (case-insensitive)."""
        return re.search(r"\b" + re.escape(material.lower()) + r"\b", text) is not None

    def _match_compound_material(self, text: str, material: str) -> bool:
        """Return True if a compound material matches `text`.

        Allows spaces or hyphens between the compound's parts, so e.g.
        "PLA-CF10" matches "PLA CF10" as well as "PLA-CF10".
        """
        parts = re.split(r"[-+\/]", material)
        if len(parts) > 1:
            pattern = r"\b" + r"[ -]".join(re.escape(p.lower()) for p in parts) + r"\b"
        else:
            pattern = r"\b" + re.escape(material.lower()) + r"\b"
        return re.search(pattern, text) is not None

    def _parse_material(self, name: str, description: str = "") -> str:
        """Parse material type from product name and description.

        Priority order:
        1. Compound material in the product name (most reliable)
        2. Mapped material in the product name
        3. Base material in the product name
        4. Material in the description (secondary)
        5. Default to PLA
        """
        name_lower = name.lower()
        desc_lower = description.lower() if description else ""

        # Compound materials first, so "PLA CF10" doesn't match as plain "PLA"
        for material in self.COMPOUND_MATERIALS:
            if self._match_compound_material(name_lower, material):
                return material

        # Mapped materials (e.g. "polycarbonate" -> "PC")
        for pattern, material in self.MATERIAL_MAPPINGS.items():
            if self._match_material_word(name_lower, pattern):
                return material

        # Base materials in the product name
        for material in self.BASE_MATERIALS:
            if self._match_material_word(name_lower, material):
                return material

        # Fall back to the description (less reliable than the name)
        for material in self.DESC_MATERIALS:
            if self._match_material_word(desc_lower, material):
                return material

        return "PLA"

    def _parse_weight(self, name: str, description: str = "") -> float | None:
        """Parse weight from product name or description."""
        text = name + " " + description

        # Check for patterns like "250g", "1kg", etc.
        for pattern in self.WEIGHT_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                grams = float(match.group(1))
                if "kg" in text.lower():
                    grams *= 1000
                return grams

        return None

    def _parse_colors(self, name: str, description: str = "") -> list[dict]:
        """Parse color information from product name and description."""
        # Common color mappings
        color_keywords = {
            "black": ("Black", "1A1A1A"),
            "white": ("White", "FFFFFF"),
            "red": ("Red", "D0021B"),
            "blue": ("Blue", "1565C0"),
            "green": ("Green", "008000"),
            "yellow": ("Yellow", "F5C518"),
            "orange": ("Orange", "F57C00"),
            "purple": ("Purple", "800080"),
            "pink": ("Pink", "FF69B4"),
            "gray": ("Grey", "9E9E9E"),
            "grey": ("Grey", "9E9E9E"),
            "silver": ("Silver", "C0C0C0"),
            "gold": ("Gold", "D4AF37"),
            "bronze": ("Bronze", "CD7F32"),
            "copper": ("Copper", "B87333"),
            "transparent": ("Transparent", "EAF2FB"),
            "clear": ("Clear", "EAF2FB"),
            "translucent": ("Translucent", "EAF2FB"),
        }

        text = (name + " " + description).lower()
        colors = []

        for keyword, (color_name, color_hex) in color_keywords.items():
            if keyword in text:
                # Avoid duplicates
                if not any(c["name"].lower() == color_name.lower() for c in colors):
                    colors.append({"name": color_name, "hex": color_hex})

        return colors

    def scrape_catalog(self) -> list[ScrapedProduct]:
        """Scrape all products from 123-3D filament catalog using Shopify API.

        Uses the Shopify Storefront API endpoint to fetch product data.
        Handles pagination to collect all products.

        Returns empty list if products cannot be scraped.
        """
        products: list[ScrapedProduct] = []

        try:
            # Fetch all products from the filament collection and filter by vendor locally
            # (the API's vendor query parameter doesn't work correctly)
            page = 1
            while True:
                url = f"{self.COLLECTION_PRODUCTS_URL}?page={page}&limit=50"
                print(f"Fetching page {page}: {url}...")

                data = self.session.get_json(url)
                products_list = data.get("products", [])

                # An empty page means we've reached the end of the catalog
                if not products_list:
                    break

                for product in products_list:
                    # Skip products with a missing title
                    if not product.get("title"):
                        continue

                    # Skip products from other vendors
                    if product.get("vendor", "").lower() != self.VENDOR_NAME.lower():
                        continue

                    scraped_product = self._parse_product(product)
                    if scraped_product:
                        products.append(scraped_product)

                print(f"  Fetched {len(products_list)} products ({len(products)} total from {self.VENDOR_NAME})")

                # A partial page (fewer than the limit) is always the last page
                if len(products_list) < 50:
                    break

                page += 1

        except ScrapingError as e:
            print(f"Error fetching catalog: {e}")
        except Exception as e:
            print(f"Error during scraping: {e}")

        return products

    def _parse_product(self, product: dict) -> ScrapedProduct | None:
        """Parse a single product from Shopify API response."""
        try:
            product_handle = product.get("handle", "")
            product_title = product.get("title", "Unknown")
            product_type = product.get("product_type", "")

            # Skip products that aren't actual filament (based on product type)
            if product_type:
                product_type_lower = product_type.lower()
                if "bundle" in product_type_lower or "pen" in product_type_lower:
                    return None

            # Also check product name for pellets (catalog sometimes has None product_type)
            if "pellet" in product_title.lower():
                return None

            # Get product URL
            product_url = normalize_url(self.base_url, f"/products/{product_handle}")

            # Collect available weights and colors from the variants
            variants = product.get("variants", [])
            available_weights = []
            colors = []

            for variant in variants:
                variant_title = variant.get("title", "")
                sku = variant.get("sku", "")

                # Extract color from option1 (e.g., "Black" from "Black / 1.75 mm / 1 kg")
                option1 = variant.get("option1", "")
                if option1 and option1.lower() != "default":
                    color_dict = self._parse_colors(option1, "")
                    if color_dict:
                        color = color_dict[0].copy()
                        if sku:
                            color["sku"] = [sku]
                        # Keep the first variant's SKU for each color name;
                        # do NOT merge SKUs from other variants
                        if not any(c["name"].lower() == color["name"].lower() for c in colors):
                            colors.append(color)

                # Parse weight from variant title (e.g., "250g", "1kg", "500g")
                weight = self._parse_weight(variant_title)
                if weight and weight not in available_weights:
                    available_weights.append(weight)

            # Parse weight from product title if no variants have weight info
            # Some products don't have variant weight info in the Shopify API
            if not available_weights:
                product_weight = self._parse_weight(product_title)
                if product_weight:
                    available_weights.append(product_weight)

            # If no colors found from variants, try the product title
            # This handles products like 3D Pen filaments that have color info in title
            if not colors:
                product_colors = self._parse_colors(product_title, "")
                if product_colors:
                    colors = product_colors

            # Skip products with no real color data (pellets, pen refills, bundles, etc.)
            if not colors:
                return None

            # Get material from product name and description
            description = product.get("body_html", "")
            material = self._parse_material(product_title, description)

            # Extract Shore hardness from product name for TPU products
            # e.g., "TPU 85A Filament" -> material = "TPU-85A"
            shore_match = re.search(self.SHORE_PATTERN, product_title)
            if shore_match and material.upper() == "TPU":
                shore_hardness = shore_match.group(1)
                material = f"TPU-{shore_hardness}"

            # Diameters are not exposed as a product field; default to 1.75mm
            diameters = [1.75]

            # Get temperature ranges from product description
            # Only include temperatures if they're actually in the product description
            # We don't "make things up" with guessed values
            extruder_temp_range = self._extract_temp_range(description, "extruder")
            bed_temp_range = self._extract_temp_range(description, "bed")

            # Determine stock status
            in_stock = any(v.get("available", False) for v in variants)
            stock_status = "in_stock" if in_stock else "out_of_stock"

            # Get SKU from first variant if available
            sku_value = None
            for variant in variants:
                sku_value = variant.get("sku", "")
                if sku_value:
                    break

            return ScrapedProduct(
                product_name=product_title,
                product_url=product_url,
                material=material,
                available_weights=sorted(available_weights),
                available_diameters=diameters,
                colors=colors,
                stock_status=stock_status,
                manufacturer_sku=sku_value,
                body_html=description,
                extruder_temp_range=extruder_temp_range,
                bed_temp_range=bed_temp_range,
            )

        except Exception as e:
            print(f"Warning: Failed to parse product {product.get('id', 'unknown')}: {e}")
            return None

    def _extract_product_line(self, product_name: str) -> str:
        """Extract product line name from product name.

        Examples:
            "123-3D Bio PLA Filament 1.75mm 1kg" -> "Bio"
            "123-3D ABS Pro Filament Orange 1.75mm 1kg" -> "Pro"
            "123-3D ABS Filament 1.75mm 1kg" -> ""
            "123-3D PLA Glitter 1.75mm 1kg" -> "Glitter"
        """
        # Remove manufacturer prefix
        name = product_name.strip()
        if name.startswith("123-3D "):
            name = name[7:].strip()

        # Remove "Filament" and anything after weight/diameter info
        name = name.split("Filament")[0].strip()

        # Extract product line
        # Product lines appear BEFORE material in the name
        # e.g., "Bio PLA", "Pro ABS", "Glitter PLA"
        parts = name.split()

        # Multi-word product lines (must check before single-word to avoid partial matches)
        # Check for "PLA CF10"
        if "PLA" in parts and "CF10" in parts:
            pla_idx = parts.index("PLA")
            cf10_idx = parts.index("CF10")
            if cf10_idx == pla_idx + 1:
                return "PLA CF10"
        # Check for "PLA-CF10"
        if "PLA-CF10" in parts:
            return "PLA-CF10"
        # Check for "FR V0"
        if "FR" in parts and "V0" in parts:
            fr_idx = parts.index("FR")
            v0_idx = parts.index("V0")
            if v0_idx == fr_idx + 1:
                return "FR V0"
        # Check for "High Speed"
        if "High" in parts and "Speed" in parts:
            high_idx = parts.index("High")
            speed_idx = parts.index("Speed")
            if speed_idx == high_idx + 1:
                return "High Speed"
        # Check for "Satin Rainbow"
        if "Satin" in parts and "Rainbow" in parts:
            satin_idx = parts.index("Satin")
            rainbow_idx = parts.index("Rainbow")
            if rainbow_idx == satin_idx + 1:
                return "Satin Rainbow"

        # Single word product lines that come before material
        product_lines = [
            "Bio",
            "Glitter",
            "PLA+",
            "PLA-C",
            "PLA-CF",
            "PLA-FR",
            "Pro",
            "Antibacterial",
            "Chameleon",
            "Glow-in-the-Dark",
            "Lightweight",
            "Marble",
            "Matte",
            "Pastel",
            "Satin",
            "Thermoactive",
            "Tough",
            "Transparent",
        ]
        for line in product_lines:
            if line in parts:
                idx = parts.index(line)
                # The next word should be material - return only the product line
                return line

        return ""

    def expand_to_filament_entries(
        self, products: list[ScrapedProduct], existing_filaments: list[dict] | None = None
    ) -> list[FilamentEntry]:
        """Convert scraped products to SpoolmanDB filament entries.

        Each color-weight combination becomes its own filament entry.
        This ensures each entry has exactly one color and one weight combination.
        """
        entries: list[FilamentEntry] = []

        for product in products:
            material = product["material"]
            product_line = self._extract_product_line(product["product_name"])

            # Determine filament name pattern
            # If product_line IS the material name (e.g., PLA-CF, PLA-FR, PLA-CF10),
            # use just {color_name} to avoid materials appearing in the name
            # Compare after normalizing hyphens to spaces for comparison
            material_normalized = material.replace("-", " ").lower()
            product_line_normalized = product_line.replace("-", " ").lower() if product_line else ""
            if product_line and material_normalized != product_line_normalized:
                name_pattern = f"{product_line} {{color_name}}"
            else:
                name_pattern = "{color_name}"

            # Temperature ranges were already extracted from the product
            # description during scraping. Keep them (even when None) so the
            # update logic preserves existing values instead of overwriting them.
            extruder_temp_range = product.get("extruder_temp_range")
            bed_temp_range = product.get("bed_temp_range")

            # Create ONE entry per color-weight combination
            for color in product["colors"]:
                for weight_obj in product["available_weights"]:
                    weight = weight_obj if isinstance(weight_obj, (int, float)) else weight_obj.get("weight", 1000)

                    entries.append(
                        {
                            "name": name_pattern,
                            "material": material,
                            "density": self._guess_density(material),
                            "weights": [{"weight": weight, "spool_type": "plastic"}],
                            "diameters": product["available_diameters"] or [1.75],
                            "colors": [color],
                            "tolerance": 0.05,
                            "extruder_temp_range": extruder_temp_range,
                            "bed_temp_range": bed_temp_range,
                        }
                    )

        return entries

    def _guess_density(self, material: str) -> float:
        """Guess density based on material type.

        Compares the material name against known materials and returns the
        appropriate density. Handles compound materials like "PLA-CF" and
        "PC+ABS" correctly by using exact or boundary-based matching.
        """
        densities = {
            "PLA": 1.24,
            "PETG": 1.27,
            "ABS": 1.04,
            "ASA": 1.06,
            "TPU": 1.20,
            "Nylon": 1.14,
            "PC": 1.22,
            "HIPS": 1.05,
            "PLA-CF": 1.28,
            "ABS-CF": 1.10,
            "PETG-CF": 1.30,
            "PC+ABS": 1.08,
            "PC-ABS": 1.08,
            "PC/ABS": 1.08,
        }

        material_upper = material.upper()
        for mat, density in densities.items():
            mat_upper = mat.upper()
            # Try exact match first
            if material_upper == mat_upper:
                return density

        # For compound materials (contain special chars), check if the material
        # name ends with or starts with the compound (with appropriate delimiter)
        compound_materials = [(m, d) for m, d in densities.items() if any(c in m.upper() for c in "-+/")]
        for mat, density in compound_materials:
            mat_upper = mat.upper()
            # Check if material ends with the compound (preceded by delimiter)
            for delimiter in ["-", "+", "/", " "]:
                if material_upper.endswith(delimiter + mat_upper):
                    return density
                # Or starts with the compound (followed by delimiter)
                if material_upper.startswith(mat_upper + delimiter):
                    return density

        # For base materials (no special chars), use word boundary matching
        # but also allow matching at start/end of string (for compounds like "PC+ABS")
        base_materials = [(m, d) for m, d in densities.items() if not any(c in m.upper() for c in "-+/")]
        for mat, density in base_materials:
            mat_upper = mat.upper()
            # Check if material contains the base material
            idx = material_upper.find(mat_upper)
            if idx != -1:
                end_idx = idx + len(mat_upper)
                # Valid match if:
                # - At start and no compound delimiter after
                # - At end and no compound delimiter before
                # - In middle with whitespace boundaries
                valid = True
                if idx > 0:
                    prev_char = material_upper[idx - 1]
                    if prev_char in "-+/":  # Compound delimiter before
                        valid = False
                if valid and end_idx < len(material_upper):
                    next_char = material_upper[end_idx]
                    if next_char in "-+/":  # Compound delimiter after
                        valid = False
                if valid:
                    return density

        return 1.24  # Default PLA-like density

    def _extract_temp_range(self, description: str, temp_type: str) -> list[int] | None:
        """Extract temperature range from product description.

        Looks for patterns like "Extruder Temp: 190-220C" or "Bed Temp: 0-50C"
        Returns a list of two integers [min, max] or None if not found.
        """
        if not description:
            return None

        # Patterns to match temperature ranges
        patterns = {
            "extruder": [
                r"extruder\s*temp(?:\s*range)?[:\s]*(\d+)\s*[-–]\s*(\d+)\s*[cC]?",
                r"(\d+)\s*[-–]\s*(\d+)\s*[cC]\s*extruder",
                r"print\s*temp(?:erature)?[:\s]*(\d+)\s*[-–]\s*(\d+)\s*[cC]?",
            ],
            "bed": [
                r"bed\s*temp(?:\s*range)?[:\s]*(\d+)\s*[-–]\s*(\d+)\s*[cC]?",
                r"(\d+)\s*[-–]\s*(\d+)\s*[cC]\s*bed",
            ],
        }

        temp_type_patterns = patterns.get(temp_type, [])
        for pattern in temp_type_patterns:
            match = re.search(pattern, description, re.IGNORECASE)
            if match:
                try:
                    return [int(match.group(1)), int(match.group(2))]
                except (ValueError, IndexError):
                    continue

        return None


# Export the scraper class
Scraper = _123DScraper
