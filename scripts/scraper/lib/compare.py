"""Compare scraped data with existing filament data.

This module provides functionality to compare scraped product data
with existing filament entries and generate a report of differences.
"""

from pathlib import Path
from typing import Any

from scripts.scraper.scrapers import FilamentEntry, ScrapedProduct
from scripts.scraper.lib.naming import match_color_names, normalize_name


def generate_comparison_report(
    scraped: list[ScrapedProduct],
    existing_data: dict,
    include_details: bool = False,
) -> dict:
    """Generate a comparison report between scraped and existing data.

    Args:
        scraped: List of scraped products
        existing_data: Existing filament data dictionary
        include_details: Whether to include detailed field comparisons

    Returns:
        Dictionary with comparison results
    """
    existing_filaments = existing_data.get("filaments", [])

    # Match scraped products to existing entries
    matching = match_filaments(scraped, existing_filaments)

    report = {
        "total_scraped": len(scraped),
        "total_existing": len(existing_filaments),
        "new_products": len(matching["new"]),
        "matched_products": len(matching["matched"]),
        "missing_products": len(matching["missing"]),
        "new": [],
        "matched": [],
        "missing": [],
    }

    # Process new products
    for item in matching["new"]:
        entry = {
            "product_name": item["product_name"],
            "material": item["material"],
            "colors": len(item["colors"]),
            "weights": item["available_weights"],
        }
        if include_details:
            entry["details"] = item
        report["new"].append(entry)

    # Process matched products
    for item in matching["matched"]:
        product = item["product"]
        existing_idx = item["existing_index"]
        existing = existing_filaments[existing_idx]

        differences = find_differences(product, existing)

        entry = {
            "product_name": product["product_name"],
            "material": product["material"],
            "differences": differences,
        }
        if include_details:
            entry["scraped"] = product
            entry["existing"] = existing
        report["matched"].append(entry)

    # Process missing products
    for entry in matching["missing"]:
        missing_entry = {
            "name": entry.get("name", "Unknown"),
            "material": entry.get("material", "Unknown"),
            "colors": len(entry.get("colors", [])),
            "weights": [w["weight"] for w in entry.get("weights", [])],
        }
        if include_details:
            missing_entry["details"] = entry
        report["missing"].append(missing_entry)

    return report


def match_filaments(scraped: list[ScrapedProduct], existing: list[dict]) -> dict[str, list[dict]]:
    """Match scraped products to existing filament entries.

    Returns a dict with keys:
        - 'matched': products that matched existing entries
        - 'new': products not found in existing data
        - 'missing': existing entries not found in scraped data
    """
    matched = []
    new = []
    existing_matched = set()

    for product in scraped:
        product_key = (
            normalize_name(product["product_name"]),
            product["material"].lower(),
        )

        product_match = None
        for idx, existing_entry in enumerate(existing):
            existing_name = existing_entry.get("name", "")
            existing_material = existing_entry.get("material", "").lower()

            if product_key == (normalize_name(existing_name), existing_material):
                product_match = idx
                break

        if product_match is not None:
            matched.append({"product": product, "existing_index": product_match})
            existing_matched.add(product_match)
        else:
            new.append(product)

    missing = [entry for idx, entry in enumerate(existing) if idx not in existing_matched]

    return {"matched": matched, "new": new, "missing": missing}


def find_differences(scraped_product: ScrapedProduct, existing_filament: dict) -> dict:
    """Find differences between a scraped product and existing filament entry.

    Args:
        scraped_product: Scraped product data
        existing_filament: Existing filament entry

    Returns:
        Dictionary with field-level differences
    """
    differences = {}

    # Compare material
    if scraped_product["material"].lower() != existing_filament.get("material", "").lower():
        differences["material"] = {
            "scraped": scraped_product["material"],
            "existing": existing_filament.get("material"),
        }

    # Compare colors
    scraped_colors = [c.get("name", "Unknown") for c in scraped_product["colors"]]
    existing_colors = [c.get("name", "Unknown") for c in existing_filament.get("colors", [])]

    color_diff = list(set(scraped_colors) - set(existing_colors))
    if color_diff:
        differences["colors_added"] = color_diff

    # Compare weights
    scraped_weights = scraped_product["available_weights"]
    existing_weights = [w.get("weight", 0) for w in existing_filament.get("weights", [])]

    weight_diff = list(set(scraped_weights) - set(existing_weights))
    if weight_diff:
        differences["weights_added"] = weight_diff

    # Compare diameters
    scraped_diameters = scraped_product["available_diameters"]
    existing_diameters = existing_filament.get("diameters", [])

    diameter_diff = list(set(scraped_diameters) - set(existing_diameters))
    if diameter_diff:
        differences["diameters_added"] = diameter_diff

    return differences


def print_comparison_report(report: dict, verbose: bool = False) -> None:
    """Print a comparison report to stdout.

    Args:
        report: Comparison report dictionary
        verbose: Whether to show detailed information
    """
    print("=" * 60)
    print("SCRAPING COMPARISON REPORT")
    print("=" * 60)
    print()
    print(f"Total products scraped:    {report['total_scraped']}")
    print(f"Total existing entries:    {report['total_existing']}")
    print()
    print(f"New products:              {report['new_products']}")
    print(f"Matched products:          {report['matched_products']}")
    print(f"Missing products:          {report['missing_products']}")
    print()

    if report["new"]:
        print("-" * 40)
        print("NEW PRODUCTS")
        print("-" * 40)
        for entry in report["new"][:10]:  # Show first 10
            print(f"  - {entry['product_name']}")
            print(f"    Material: {entry['material']}")
            print(f"    Colors: {entry['colors']}, Weights: {entry['weights']}")
            if verbose and "details" in entry:
                print(f"    URL: {entry['details'].get('product_url', 'N/A')}")
        if len(report["new"]) > 10:
            print(f"  ... and {len(report['new']) - 10} more")
        print()

    if report["matched"]:
        print("-" * 40)
        print("MATCHED PRODUCTS WITH CHANGES")
        print("-" * 40)
        for entry in report["matched"]:
            if entry["differences"]:
                print(f"  - {entry['product_name']}")
                print(f"    Material: {entry['material']}")
                for field, diff in entry["differences"].items():
                    print(f"      {field}: {diff}")
                if verbose:
                    if "scraped" in entry:
                        print(f"      Scraped colors: {[c['name'] for c in entry['scraped']['colors']]}")
                    if "existing" in entry:
                        print(f"      Existing colors: {[c['name'] for c in entry['existing'].get('colors', [])]}")
        print()

    if report["missing"]:
        print("-" * 40)
        print("MISSING PRODUCTS (in existing but not scraped)")
        print("-" * 40)
        for entry in report["missing"][:10]:
            print(f"  - {entry['name']}")
            print(f"    Material: {entry['material']}")
            if verbose and "details" in entry:
                print(f"    Details: {entry['details']}")
        if len(report["missing"]) > 10:
            print(f"  ... and {len(report['missing']) - 10} more")
        print()

    print("=" * 60)
    print("END OF REPORT")
    print("=" * 60)


def save_report(report: dict, output_path: Path) -> None:
    """Save comparison report to a JSON file.

    Args:
        report: Comparison report dictionary
        output_path: Path to save the report
    """
    import json

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)


def generate_recommendations(report: dict, scraped: list[ScrapedProduct]) -> dict:
    """Generate recommendations based on comparison.

    Args:
        report: Comparison report dictionary
        scraped: List of scraped products

    Returns:
        Dictionary with recommendations
    """
    recommendations = {
        "update_existing": [],
        "add_new": [],
        "review_missing": [],
    }

    # Recommendations for matched products with changes
    for entry in report["matched"]:
        if entry["differences"]:
            recommendations["update_existing"].append(
                {
                    "name": entry["product_name"],
                    "material": entry["material"],
                    "changes": entry["differences"],
                }
            )

    # Recommendations for new products
    for entry in report["new"]:
        recommendations["add_new"].append(
            {
                "name": entry["product_name"],
                "material": entry["material"],
                "weights": entry["weights"],
                "colors": entry["colors"],
            }
        )

    # Recommendations for missing products
    recommendations["review_missing"] = [
        {
            "name": entry["name"],
            "material": entry["material"],
        }
        for entry in report["missing"]
    ]

    return recommendations
