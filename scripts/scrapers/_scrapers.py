"""Base scraper module containing shared utilities."""

import json
import re
import subprocess
import sys
from abc import ABC, abstractmethod
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

import requests


class BaseScraper(ABC):
    """Base class for all scrapers."""

    BASE_URL: str = ""
    FILENAME: str  # Output file under filaments/ - must be set by subclasses
    BRAND: str = ""  # Brand string stripped from names by clean_name()

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "",
        "X-Requested-With": "XMLHttpRequest",
    }

    def __init__(self, root_dir: str = "."):
        self.root_dir = Path(root_dir)
        self.existing_data: Optional[Dict] = None
        self.lookup: Dict = {}
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    @property
    def existing_path(self) -> Path:
        """Path to existing data file."""
        return self.root_dir / "filaments" / self.FILENAME

    @abstractmethod
    def fetch_products(self) -> List[Dict]:
        """Fetch all products from the source."""
        pass

    @abstractmethod
    def extract_material(self, title: str) -> tuple:
        """Extract material and name template from product title."""
        pass

    @abstractmethod
    def extract_colors_from_variants(self, variants: List[Dict]) -> Dict:
        """Extract color data from variants."""
        pass

    @abstractmethod
    def process_product(self, product: Dict) -> Optional[Dict]:
        """Process a single product and return scraped data."""
        pass

    def load_existing(self) -> bool:
        """Load existing data file and build the lookup index."""
        if not self.existing_path.exists():
            print(f"Warning: {self.existing_path} not found", file=sys.stderr)
            return False
        with open(self.existing_path, encoding="utf-8") as f:
            self.existing_data = json.load(f)
        self.lookup = self._build_lookup()
        return True

    def _build_lookup(self) -> Dict:
        """Index existing filaments by (material, name), then weight, diameter and color.

        Weight is in grams and diameter in mm - the same units normalize_weight
        and normalize_diameter produce from scraped variant titles - so lookup
        keys match the (weight, diameter, color) keys scrapers build.
        """
        lookup = defaultdict(lambda: defaultdict(set))
        if not self.existing_data:
            return lookup
        for f in self.existing_data.get("filaments", []):
            material = f["material"]
            name = f["name"]
            for weight_entry in f.get("weights", []):
                weight = float(weight_entry["weight"])
                for diameter in f.get("diameters", []):
                    diameter_mm = float(diameter)
                    for color in f.get("colors", []):
                        # Index the combination even when no SKUs are recorded
                        # yet, so the filament is recognized as existing.
                        sku_set = lookup[(material, name)][(weight, diameter_mm, color["name"])]
                        for sku in color.get("sku", []):
                            sku_set.add(sku)
        return lookup

    def get(self, url: str, headers: Optional[Dict] = None, **kwargs) -> Optional[Dict]:
        """Fetch JSON from a URL using the shared session."""
        try:
            resp = self.session.get(url, headers=headers, timeout=30, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            print(f"Error fetching {url}: {e}", file=sys.stderr)
            return None

    def normalize_weight(self, weight_str: str) -> Optional[float]:
        """Normalize a weight string like '1kg', '2.3 kg' or '1000g' to grams.

        Returns None when no weight can be parsed. Callers must not guess a
        default: a wrong weight places SKUs on the wrong filament entry.
        """
        match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g)\b", weight_str.lower())
        if not match:
            return None
        value = float(match.group(1))
        grams = value if match.group(2) == "g" else value * 1000
        return round(grams, 3)

    def normalize_diameter(self, diameter_str: str) -> Optional[float]:
        """Extract a diameter in mm from a string like '1.75mm'.

        Returns None when no diameter can be parsed.
        """
        match = re.search(r"(\d+(?:\.\d+)?)\s*mm\b", diameter_str.lower())
        return float(match.group(1)) if match else None

    def clean_name(self, name: str) -> str:
        """Clean up product/filament names."""
        name = re.sub(r"\s+", " ", name).strip()
        if self.BRAND:
            name = re.sub(rf"{re.escape(self.BRAND)}\s+", "", name)
        name = re.sub(r"\s+Filament$", "", name)
        name = re.sub(r"\s+Pack$", "", name)
        name = re.sub(r"\s+\(\d\+\)$", "", name)
        return name.strip()

    def save_existing(self) -> None:
        """Write existing data back to the file, formatted with Prettier.

        Handles all file output for scrapers so they never touch the
        filesystem directly. Falls back to plain JSON if Prettier fails.
        """
        with open(self.existing_path, "w", encoding="utf-8") as f:
            json.dump(self.existing_data, f, indent=2)
            f.write("\n")
        self._format_with_prettier()

    def _format_with_prettier(self) -> None:
        """Run Prettier over the output file so it matches `make format`."""
        try:
            subprocess.run(
                [
                    "uv",
                    "run",
                    "--quiet",
                    "npx",
                    "--yes",
                    "prettier@3.10.2",
                    "--write",
                    "--log-level",
                    "warn",
                    str(self.existing_path),
                ],
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError) as e:
            print(
                f"Warning: Prettier formatting failed, leaving file as written: {e}",
                file=sys.stderr,
            )
