#!/usr/bin/env python3
"""Update 123-3D filament data from the live Shopify site.

This module provides a scraper for 123-3D filament products. It fetches
filament product data from the 123-3D Shopify store and compares it with
the existing filaments/1233d.json file to identify and apply updates:

- New filament products
- Missing SKUs for existing colors
- Missing weight/diameter combinations

Usage (from main entry point):
    # Dry run - show what would be updated
    python scripts/scraper.py 1233d --dry-run

    # Apply updates to filaments/1233d.json (default)
    python scripts/scraper.py 1233d
"""

import re
import sys
import time
from collections import defaultdict

from scripts.scrapers._scrapers import BaseScraper


class Scrape1233DScraper(BaseScraper):
    """Scraper for 123-3D filament products."""

    FILENAME = "1233d.json"
    BRAND = "123-3D"
    BASE_URL = "https://www.123-3d.co.uk"

    # Material patterns for identifying filament types
    MATERIAL_PATTERNS = [
        (r"PLA Pro", "PLA", "Pro {color_name}"),
        (r"PLA Matte", "PLA", "Matte {color_name}"),
        (r"PLA Satin", "PLA", "Satin {color_name}"),
        (r"PLA Satin Rainbow", "PLA", "Satin Rainbow {color_name}"),
        (r"PLA Chameleon", "PLA", "Chameleon {color_name}"),
        (r"PLA Glow-in-the-Dark", "PLA", "Glow-in-the-Dark {color_name}"),
        (r"PLA High Speed", "PLA", "High Speed {color_name}"),
        (r"PLA Lightweight", "PLA", "Lightweight {color_name}"),
        (r"PLA Marble", "PLA", "Marble {color_name}"),
        (r"PLA Transparent", "PLA", "Transparent {color_name}"),
        (r"PLA Antibacterial", "PLA", "Antibacterial {color_name}"),
        (r"PLA Tough", "PLA", "Tough {color_name}"),
        (r"PLA FR", "PLA", "FR {color_name}"),
        (r"PLA-CF10", "PLA-CF10", "{color_name}"),
        (r"PLA-CF15", "PLA-CF15", "{color_name}"),
        (r"PLA-GF", "PLA-GF", "{color_name}"),
        (r"PLA", "PLA", "{color_name}"),
        (r"ABS Pro", "ABS", "Pro {color_name}"),
        (r"ABS-FR|ABS\+FR", "ABS+FR", "{color_name}"),
        (r"ABS", "ABS", "{color_name}"),
        (r"ASA+FR|ASA-FR", "ASA+FR", "{color_name}"),
        (r"ASA-CF10", "ASA-CF10", "{color_name}"),
        (r"ASA-CF", "ASA-CF", "{color_name}"),
        (r"ASA-GF", "ASA-GF", "{color_name}"),
        (r"ASA", "ASA", "{color_name}"),
        (r"PC\+ABS FR V0", "PC+ABS", "FR V0 {color_name}"),
        (r"PC-CF", "PC-CF", "{color_name}"),
        (r"PC\+ABS", "PC+ABS", "{color_name}"),
        (r"PC", "PC", "{color_name}"),
        (r"HIPS", "HIPS", "{color_name}"),
        (r"PCTG", "PCTG", "{color_name}"),
        (r"PA12-CF15", "PA12-CF15", "{color_name}"),
        (r"PA6-CF15", "PA6-CF15", "{color_name}"),
        (r"TPU-?85A", "TPU-85A", "{color_name}"),
        (r"TPU-?98A", "TPU-98A", "{color_name}"),
        (r"TPU-?82A", "TPU-82A", "{color_name}"),
        (r"TPU-?95A", "TPU-95A", "{color_name}"),
        (r"PETG", "PETG", "{color_name}"),
        (r"PET", "PET", "{color_name}"),
    ]

    def fetch_products(self) -> list:
        """Fetch all 123-3D filament products."""
        url = f"{self.BASE_URL}/collections/filament/products.json"
        params = {"page": 1, "limit": 100, "sort_by": "title-ascending"}

        all_products = []
        while True:
            data = self.get(url, params=params)
            if not data:
                break
            products = data.get("products", [])
            if not products:
                break

            all_products.extend(products)
            if len(products) < 100:
                break
            params["page"] += 1
            time.sleep(0.5)  # Rate limiting

        return all_products

    def extract_material(self, title: str) -> tuple:
        """Extract material and name template from product title.

        Returns (material, name_template) or (None, None) if not a filament.
        """
        if "Filament" not in title:
            return None, None
        if "Pack" in title or "Pack)" in title or "Bundle" in title or "Starterpack" in title:
            return None, None

        for pattern, material, name in self.MATERIAL_PATTERNS:
            if re.search(pattern, title, re.IGNORECASE):
                return material, name
        return None, None

    def extract_colors_from_variants(self, variants: list) -> dict:
        """Extract color information from variants, skipping variants without a SKU."""
        colors = defaultdict(list)
        for v in variants:
            title = v.get("title", "")
            sku = v.get("sku", "")
            if not sku:
                continue

            parts = [p.strip() for p in title.split("/")]
            if len(parts) >= 3:
                name = self.clean_name(parts[0])
                diameter = self.normalize_diameter(parts[1])
                weight = self.normalize_weight(parts[2])
                if weight is None or diameter is None:
                    print(
                        f"Warning: could not parse weight/diameter from variant {title!r}, skipping",
                        file=sys.stderr,
                    )
                    continue

                colors[name].append(
                    {
                        "weight": weight,
                        "diameter": diameter,
                        "sku": sku,
                    }
                )
        return dict(colors)

    def process_product(self, product: dict) -> dict:
        """Process a single product and return scraped data."""
        handle = product.get("handle", "")
        title = product.get("title", "")

        material, name_template = self.extract_material(title)
        if not material:
            return None

        variants = product.get("variants", [])
        colors = self.extract_colors_from_variants(variants)

        # Group by weight/diameter/color
        groups = defaultdict(list)
        for color_name, entries in colors.items():
            for entry in entries:
                groups[(entry["weight"], entry["diameter"], color_name)].append(entry["sku"])

        return {
            "handle": handle,
            "title": title,
            "material": material,
            "name_template": name_template,
            "groups": dict(groups),
        }

    def analyze(self) -> tuple:
        """Analyze products for updates."""
        if not self.load_existing():
            return [], [], []

        products = self.fetch_products()
        filament_products = [p for p in products if self.BRAND in p.get("title", "")]

        changes = []
        new_items = []
        updated = []

        for product in filament_products:
            data = self.process_product(product)
            if not data:
                continue

            material = data["material"]
            name_template = data["name_template"]
            key = (material, name_template)
            existing_colors = self.lookup.get(key, {})

            if existing_colors:
                # Check for missing SKUs
                for (weight, diameter, color_name), skus in data["groups"].items():
                    existing_skus = existing_colors.get((weight, diameter, color_name), set())
                    for sku in skus:
                        if sku not in existing_skus:
                            changes.append(
                                {
                                    "type": "add_sku",
                                    "filament": name_template,
                                    "material": material,
                                    "weight": weight,
                                    "diameter": diameter,
                                    "color": color_name,
                                    "sku": sku,
                                }
                            )
                updated.append(product.get("title", ""))
            else:
                new_items.append(data)

        return changes, new_items, updated

    def apply(self, changes: list, dry_run: bool = False) -> int:
        """Apply updates to filaments/1233d.json."""
        if dry_run:
            print("\n=== DRY RUN - No changes applied ===")
            return 0

        if changes:
            print(f"\nApplying {len(changes)} SKU updates...", file=sys.stderr)
            # Index each entry under every (material, name, weight, diameter)
            # combination it covers, so SKUs land on the right entry even when
            # several entries share a material and name.
            filaments = {}
            for f in self.existing_data.get("filaments", []):
                for weight_obj in f.get("weights", []):
                    for diameter in f.get("diameters", []):
                        key = (f["material"], f["name"], float(weight_obj["weight"]), float(diameter))
                        filaments.setdefault(key, f)

            unplaced = []
            for c in changes:
                filament = filaments.get((c["material"], c["filament"], c["weight"], c["diameter"]))
                if filament is None:
                    unplaced.append((c, "no entry covers this weight/diameter"))
                    continue
                for color in filament.get("colors", []):
                    if color["name"] == c["color"]:
                        skus = color.setdefault("sku", [])
                        if c["sku"] not in skus:
                            skus.append(c["sku"])
                            print(f"  Added SKU {c['sku']} to {color['name']}", file=sys.stderr)
                        break
                else:
                    unplaced.append((c, f"color {c['color']!r} not found"))

            if unplaced:
                print(f"\n{len(unplaced)} changes could not be applied automatically:", file=sys.stderr)
                for c, reason in unplaced:
                    label = f"{c['weight'] / 1000:g}kg {c['diameter']:g}mm {c['color']}"
                    print(
                        f"  - {c['material']} {c['filament']} [{label}]: {c['sku']} ({reason})",
                        file=sys.stderr,
                    )

            self.save_existing()
            applied = len(changes) - len(unplaced)
            print(f"\nWrote {self.existing_path} - {applied} of {len(changes)} changes applied", file=sys.stderr)

        return 0


# Entry point - called by scripts/scraper.py
def run(dry_run: bool = False) -> int:
    """Run the 123-3D scraper. Applies changes unless dry_run=True."""
    scraper = Scrape1233DScraper()
    changes, new_items, updated = scraper.analyze()

    print(f"\nFound {len(changes)} SKUs to add")
    print(f"Found {len(new_items)} new filaments to add")
    print(f"Found {len(updated)} existing filaments with updates")

    if changes:
        print("\nSKUs to add:")
        for c in changes:
            label = f"{c['weight'] / 1000:g}kg {c['diameter']:g}mm {c['color']}"
            print(f"  - {c['filament']} [{label}]: {c['sku']}")

    if new_items:
        print("\nNew filaments:")
        for f in new_items:
            print(f"  - {f['title']}")

    return scraper.apply(changes, dry_run=dry_run)
