"""This script takes in the directory of filament json files, expands them and writes them to a single output json."""

from enum import StrEnum
import json
from pathlib import Path
from typing import Iterator
from typing import TypedDict, NotRequired


class SpoolType(StrEnum):
    PLASTIC = "plastic"
    CARDBOARD = "cardboard"
    METAL = "metal"
    REFILL = "refill"


class Finish(StrEnum):
    MATTE = "matte"
    GLOSSY = "glossy"


class Fill(StrEnum):
    GLASS_FIBER = "glass fiber"
    CARBON_FIBER = "carbon fiber"
    WOOD = "wood"


class MultiColorDirection(StrEnum):
    COAXIAL = "coaxial"
    LONGITUDINAL = "longitudinal"


class Pattern(StrEnum):
    MARBLE = "marble"
    SPARKLE = "sparkle"


class Weight(TypedDict):
    weight: float
    spool_weight: NotRequired[float]
    spool_type: NotRequired[SpoolType | None]


class Color(TypedDict):
    name: str
    transmission_distance: NotRequired[float]
    display_name: NotRequired[str]
    hex: NotRequired[str | None]
    hexes: NotRequired[list[str]]
    fill: NotRequired[Fill | None]
    finish: NotRequired[Finish | None]
    multi_color_direction: NotRequired[MultiColorDirection | None]
    pattern: NotRequired[Pattern | None]
    translucent: NotRequired[bool]
    glow: NotRequired[bool]
    country_of_origin: NotRequired[str]
    sds_url: NotRequired[str]
    tds_url: NotRequired[str]
    sku: NotRequired[list[str]]
    eans: NotRequired[list[str]]


class Filament(TypedDict):
    name: str
    material: str
    density: float
    weights: list[Weight]
    diameters: list[float]
    colors: list[Color]
    extruder_temp: NotRequired[int]
    extruder_temp_range: NotRequired[list[int]]
    bed_temp: NotRequired[int]
    bed_temp_range: NotRequired[list[int]]
    fill: NotRequired[Fill | None]
    finish: NotRequired[Finish | None]
    multi_color_direction: NotRequired[MultiColorDirection | None]
    pattern: NotRequired[Pattern | None]
    translucent: NotRequired[bool]
    glow: NotRequired[bool]
    country_of_origin: NotRequired[str]
    sds_url: NotRequired[str]
    tds_url: NotRequired[str]


SPOOL_TYPE_MAP = {
    None: "n",
    SpoolType.PLASTIC: "p",
    SpoolType.CARDBOARD: "c",
    SpoolType.METAL: "m",
    SpoolType.REFILL: "r",
}

COMPILED_SPOOL_TYPES = {
    SpoolType.PLASTIC,
    SpoolType.CARDBOARD,
    SpoolType.METAL,
    SpoolType.REFILL,
    "plastic",
    "cardboard",
    "metal",
    "refill",
}


def normalize_spool_type(
    spool_type: SpoolType | str | None,
) -> str | None:
    """Validate a source spool_type and return it as a plain string (or None)."""
    if spool_type is None:
        return None
    if spool_type in COMPILED_SPOOL_TYPES:
        return str(spool_type)
    raise ValueError(f"Unsupported source spool_type: {spool_type!r}")


def publish_spool_type(spool_type: str | None) -> str | None:
    """Return the spool_type value Spoolman accepts in the published catalog.

    Spoolman only accepts plastic, cardboard and metal (or null), and rejects the
    whole file if any record has another value. Refills are published as null and
    marked with is_refill instead.
    """
    if spool_type == SpoolType.REFILL:
        return None
    return spool_type


def generate_id(
    *,
    manufacturer: str,
    name: str,
    material: str,
    weight: float,
    diameter: float,
    spool_type: SpoolType | str | None,
) -> str:
    """Generates a unique ID for the given filament data."""
    # Remove any non-ascii from name
    name = name.encode("ascii", "ignore").decode()
    weight_s = f"{weight:.0f}"
    diameter_s = f"{diameter:.2f}".replace(".", "")
    spooltype_s = SPOOL_TYPE_MAP[spool_type]
    return f"{manufacturer.lower()}_{material.lower()}_{name.lower()}_{weight_s}_{diameter_s}_{spooltype_s}".replace(
        " ", ""
    )


def expand_filament_data(manufacturer: str, data: Filament) -> Iterator[dict]:
    """Expands the given filament data by generating multiple filament objects based on the weights, diameters, and colors."""
    name = data["name"]
    material = data["material"]
    density = data["density"]
    weights = data["weights"]
    diameters = data["diameters"]
    colors = data["colors"]
    extruder_temp = data.get("extruder_temp", None)
    extruder_temp_range = data.get("extruder_temp_range", None)
    bed_temp = data.get("bed_temp", None)
    bed_temp_range = data.get("bed_temp_range", None)
    fill = data.get("fill", None)
    finish = data.get("finish", None)
    multi_color_direction = data.get("multi_color_direction", None)
    pattern = data.get("pattern", None)
    translucent = data.get("translucent", False)
    glow = data.get("glow", False)
    country_of_origin = data.get("country_of_origin", None)
    sds_url = data.get("sds_url", None)
    tds_url = data.get("tds_url", None)

    for weight_obj in weights:
        weight = weight_obj["weight"]
        spool_weight = weight_obj.get("spool_weight", None)
        if "is_refill" in weight_obj:
            raise ValueError("is_refill is no longer supported; use spool_type 'refill'")
        spool_type = normalize_spool_type(weight_obj.get("spool_type", None))

        for diameter in diameters:
            for color_obj in colors:
                color_name = color_obj["name"]
                color_display_name = color_obj.get("display_name", None)
                color_hex = color_obj.get("hex", None)
                color_hexes = color_obj.get("hexes", None)
                color_fill = color_obj.get("fill", None)
                color_finish = color_obj.get("finish", None)
                color_multi_color_direction = color_obj.get(
                    "multi_color_direction", None
                )
                color_pattern = color_obj.get("pattern", None)
                color_translucent = color_obj.get("translucent", None)
                color_glow = color_obj.get("glow", None)
                color_sku = color_obj.get("sku", None)
                color_eans = color_obj.get("eans", None)

                if color_fill is None:
                    color_fill = fill

                if color_finish is None:
                    color_finish = finish

                if color_multi_color_direction is None:
                    color_multi_color_direction = multi_color_direction

                if color_pattern is None:
                    color_pattern = pattern

                if color_translucent is None:
                    color_translucent = translucent

                if color_glow is None:
                    color_glow = glow

                formatted_name = name.format(color_name=color_name)
                output_name = color_display_name or formatted_name

                if "hex" not in color_obj and color_hexes is None:
                    raise ValueError(
                        f"Filament {formatted_name} by {manufacturer} has no hex or hexes specified."
                    )

                if "hex" in color_obj and "hexes" in color_obj:
                    raise ValueError(
                        f"Filament {formatted_name} by {manufacturer} has both hex and hexes specified."
                    )

                if color_multi_color_direction is not None and color_hexes is None:
                    raise ValueError(
                        f"Filament {formatted_name} by {manufacturer} has no hexes specified but multi_color_direction is set."
                    )

                if color_multi_color_direction is None and color_hexes is not None:
                    raise ValueError(
                        f"Filament {formatted_name} by {manufacturer} has hexes specified but no multi_color_direction is set."
                    )

                yield {
                    "id": generate_id(
                        manufacturer=manufacturer,
                        name=formatted_name,
                        material=material,
                        weight=weight,
                        diameter=diameter,
                        spool_type=spool_type,
                    ),
                    "manufacturer": manufacturer,
                    "name": output_name,
                    "material": material,
                    "density": density,
                    "weight": weight,
                    "spool_weight": spool_weight,
                    "spool_type": publish_spool_type(spool_type),
                    "is_refill": spool_type == SpoolType.REFILL,
                    "diameter": diameter,
                    "color_hex": color_hex,
                    "color_hexes": color_hexes,
                    "transmission_distance": color_obj.get("transmission_distance"),
                    "extruder_temp": extruder_temp,
                    "extruder_temp_range": extruder_temp_range,
                    "bed_temp": bed_temp,
                    "bed_temp_range": bed_temp_range,
                    "fill": color_fill,
                    "finish": color_finish,
                    "multi_color_direction": color_multi_color_direction,
                    "pattern": color_pattern,
                    "translucent": color_translucent,
                    "glow": color_glow,
                    "sku": color_sku,
                    "eans": color_eans,
                    "country_of_origin": country_of_origin,
                    "sds_url": sds_url,
                    "tds_url": tds_url,
                }


def get_filaments_from_data(data: dict) -> Iterator[dict]:
    """Retrieves filaments from the provided data, assigns the manufacturer to each filament, and returns the list of filaments."""
    for filament_data in data["filaments"]:
        yield from expand_filament_data(data["manufacturer"], filament_data)


def load_json(file: Path) -> dict:
    """A function that loads JSON data from a file and returns it as a dictionary."""
    with file.open() as f:
        return json.load(f)


def compile_filaments():
    """Compiles all filament data from JSON files in the "filaments" directory and writes it to a single output JSON file."""
    all_filaments = []
    for file in Path("filaments").glob("*.json"):
        print(f"Compiling {file}")
        all_filaments.extend(get_filaments_from_data(load_json(file)))

    # Validate that all ids are unique. Find the non-unique ones and print them.
    seen_ids = set()
    duplicates = [
        f for f in all_filaments if f["id"] in seen_ids or seen_ids.add(f["id"])
    ]
    if duplicates:
        print("ERROR: Non-unique filament IDs found:")
        for f in duplicates:
            print(f["id"])
        raise ValueError("Found non-unique ids")

    # Sort the filaments by manufacturer, material, then name
    all_filaments.sort(key=lambda x: (x["manufacturer"], x["material"], x["name"]))

    print("Writing all filaments to 'filaments.json'")
    with Path("filaments.json").open("w", encoding="utf-8") as f:
        json.dump(all_filaments, f, indent=2)


if __name__ == "__main__":
    print("Compiling all filaments...")
    compile_filaments()
    print("Done!")
