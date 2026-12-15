"""Semantic data integrity checks for SpoolmanDB source files."""

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional

from scripts.lib.ignored_warnings import (
    compute_warning_hash,
    get_ignored_warning_ids,
    load_ignored_warnings,
)

# ISO 3166-1 alpha-2 country codes. country_of_origin must be one of these when set.
ISO_3166_1_ALPHA_2 = frozenset("""
    AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ
    BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR
    CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
    GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU
    ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ
    LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ
    MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF
    PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI
    SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR
    TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
    """.split())

# A filler is not a polymer, with or without a loading (CF, GF15, 15% Carbon Fiber).
FILLER_ONLY = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%\s*)?(?:cf|gf|(?:carbon|glass)[ -]?fib(?:er|re))(?:[ -]?\d+(?:\.\d+)?\s*%?)?",
    re.IGNORECASE,
)


def validate_gtin_checksum(gtin_str: str) -> bool:
    """Validate GTIN Mod-10 checksum for 8, 12, 13, or 14 digit strings."""
    if not isinstance(gtin_str, str) or not gtin_str.isdigit():
        return False
    if len(gtin_str) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in gtin_str]
    check_digit = digits[-1]
    payload = digits[:-1]
    payload.reverse()
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(payload))
    calculated = (10 - (total % 10)) % 10
    return check_digit == calculated


def check_source_data_semantics(
    filaments_dir: Path,
    materials_path: Path,
    source_data: Dict[str, dict] | None = None,
    materials_data: dict | None = None,
    ignored_warnings_root: Path | None = None,
) -> Tuple[List[str], List[str]]:
    """Perform semantic validation on source filament JSON files.

    Pass ``source_data`` (filename -> parsed JSON) and/or ``materials_data``
    (parsed materials dict) to reuse data that was already loaded, so the
    files are not opened a second time.

    Pass ``ignored_warnings_root`` to enable ignoring warnings via
    docs/ignored_warnings.json.

    Returns:
        (errors, warnings): Tuple of error message strings and warning message strings.
    """
    errors: List[str] = []
    warnings: List[str] = []

    # Load ignored warnings if root is provided
    ignored_ids: set = set()
    if ignored_warnings_root is not None:
        try:
            ignored_warnings = load_ignored_warnings(ignored_warnings_root)
            ignored_ids = get_ignored_warning_ids(ignored_warnings)
        except ValueError:
            # If the file is malformed, treat all warnings as active
            pass

    if materials_data is None:
        try:
            with materials_path.open(encoding="utf-8") as f:
                materials_data = json.load(f)
        except Exception as exc:
            errors.append(f"Failed to load materials from {materials_path}: {exc}")
            return errors, warnings

    valid_materials = {m["material"] for m in materials_data if "material" in m}
    valid_materials_lower = {m["material"].lower() for m in materials_data if "material" in m}

    for mat in sorted(valid_materials):
        if FILLER_ONLY.fullmatch(mat.strip()):
            errors.append(
                f"{materials_path.name}: '{mat}' is a filler, not a material; use a polymer such as PETG-{mat}"
            )

    mfr_to_file: Dict[str, str] = {}
    gtin_locations: Dict[str, List[Tuple[str, str, str, str, str]]] = {}

    if source_data is not None:
        sources = list(source_data.items())
    else:
        sources = []
        for fpath in sorted(filaments_dir.glob("*.json")):
            fname = fpath.name
            try:
                with fpath.open(encoding="utf-8") as f:
                    sources.append((fname, json.load(f)))
            except Exception as exc:
                errors.append(f"Failed to parse JSON in {fname}: {exc}")

    for fname, data in sources:
        mfr = data.get("manufacturer", "")
        if not mfr:
            errors.append(f"{fname}: missing top-level 'manufacturer'")
            continue

        mfr_lower = mfr.lower()
        if mfr_lower in mfr_to_file:
            other_file = mfr_to_file[mfr_lower]
            errors.append(f"Duplicate manufacturer '{mfr}' (case-insensitive) found in '{other_file}' and '{fname}'")
        else:
            mfr_to_file[mfr_lower] = fname

        filaments = data.get("filaments", [])
        for fil in filaments:
            fil_name = fil.get("name", "<unnamed>")

            mat = fil.get("material")
            if mat and FILLER_ONLY.fullmatch(mat.strip()):
                errors.append(
                    f"{fname}: manufacturer '{mfr}', filament '{fil_name}' uses '{mat}' without a base polymer"
                )
            elif mat and mat not in valid_materials and mat.lower() not in valid_materials_lower:
                errors.append(
                    f"{fname}: manufacturer '{mfr}', filament '{fil_name}' references unknown material '{mat}'"
                )

            coo = fil.get("country_of_origin")
            if coo is not None:
                if not isinstance(coo, str) or coo not in ISO_3166_1_ALPHA_2:
                    errors.append(
                        f"{fname}: manufacturer '{mfr}', filament '{fil_name}' has invalid "
                        f"country_of_origin {coo!r}; must be an ISO 3166-1 alpha-2 code "
                        f"(e.g. US, CN, DE)"
                    )

            for temp_field in ("extruder_temp_range", "bed_temp_range"):
                trange = fil.get(temp_field)
                if trange and isinstance(trange, list) and len(trange) == 2:
                    if trange[0] > trange[1]:
                        errors.append(
                            f"{fname}: manufacturer '{mfr}', filament '{fil_name}' has invalid {temp_field} [{trange[0]}, {trange[1]}]: min > max"
                        )

            for c in fil.get("colors", []) or []:
                color_name = c.get("name", "<unnamed>")
                for gtin in c.get("eans", []) or []:
                    loc = (fname, mfr, fil_name, color_name, "eans")
                    if gtin not in gtin_locations:
                        gtin_locations[gtin] = []
                    gtin_locations[gtin].append(loc)

                    if len(gtin) not in (8, 12, 13, 14):
                        errors.append(
                            f"Invalid GTIN length ({len(gtin)}) for '{gtin}': manufacturer '{mfr}', filament '{fil_name}', color '{color_name}', field 'eans'"
                        )
                    elif not validate_gtin_checksum(gtin):
                        errors.append(
                            f"Invalid GTIN Mod-10 checksum for '{gtin}': manufacturer '{mfr}', filament '{fil_name}', color '{color_name}', field 'eans'"
                        )

    for gtin, locs in sorted(gtin_locations.items()):
        if len(locs) > 1:
            loc_descs = [f"'{l[0]}' ({l[1]} / {l[2]} / {l[3]} / {l[4]})" for l in locs]
            warning_msg = f"Duplicate GTIN '{gtin}' found in {len(locs)} places: {', '.join(loc_descs)}"
            warning_hash = compute_warning_hash("semantics", warning_msg)
            if warning_hash not in ignored_ids:
                warnings.append(warning_msg)

    return errors, warnings
