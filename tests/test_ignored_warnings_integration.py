"""Integration tests for ignored warnings with the validator's reporting."""

import json

from scripts.lib.data_semantics import check_duplicate_gtins, check_filament_semantics, known_materials
from scripts.lib.ignored_warnings import compute_warning_hash, load_ignored_ids
from scripts.validate import Finding, Report

KNOWN = known_materials([{"material": "PLA", "density": 1.24}])

# Two manufacturers share one valid GTIN (a duplicate warning); a third has an
# invalid-checksum GTIN (an error).
SOURCES = [
    (
        "f1.json",
        {
            "manufacturer": "BrandA",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Red", "hex": "FF0000", "eans": ["4006381333931"]}],
                }
            ],
        },
    ),
    (
        "f2.json",
        {
            "manufacturer": "BrandB",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Blue", "hex": "0000FF", "eans": ["4006381333931"]}],
                }
            ],
        },
    ),
    (
        "f3.json",
        {
            "manufacturer": "BrandC",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Green", "hex": "00FF00", "eans": ["4006381333930"]}],
                }
            ],
        },
    ),
]


def ignore_duplicate_gtin(tmp_path, message):
    """Write an ignored_warnings.json that ignores one duplicate-GTIN warning."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ignored_warnings.json").write_text(
        json.dumps(
            {
                "duplicates": [],
                "warnings": [
                    {
                        "id": compute_warning_hash("gtin", message),
                        "message": message,
                        "reason": "Test: duplicate GTIN is intentional",
                    }
                ],
            }
        )
    )


def test_duplicate_gtin_ignored(tmp_path):
    """A duplicate GTIN warning listed in ignored_warnings.json is filtered out."""
    warnings = check_duplicate_gtins(SOURCES)
    assert len(warnings) == 1
    assert "Duplicate GTIN" in warnings[0]

    ignore_duplicate_gtin(tmp_path, warnings[0])

    report = Report(load_ignored_ids(tmp_path))
    report.add_many([Finding("warning", "gtin", "cross-file checks", w) for w in warnings])
    assert report.ignored_count == 1
    assert not report.warnings


def test_other_warnings_not_ignored(tmp_path):
    """Ignoring one warning does not swallow the others."""
    warnings = check_duplicate_gtins(SOURCES)
    assert len(warnings) == 1

    ignore_duplicate_gtin(tmp_path, warnings[0])

    report = Report(load_ignored_ids(tmp_path))
    report.add_many([Finding("warning", "gtin", "cross-file checks", w) for w in warnings])
    for _fname, data in SOURCES:
        for filament in data["filaments"]:
            errors, _ = check_filament_semantics(data["manufacturer"], filament, KNOWN)
            report.add_many(
                [
                    Finding("error", category, "filaments/f3.json", message, "", hint)
                    for category, message, hint in errors
                ]
            )

    # The duplicate GTIN warning is ignored ...
    assert report.ignored_count == 1
    assert not report.warnings
    # ... but the invalid-checksum error is not (errors are never ignored).
    assert len(report.errors) == 1
    assert "Invalid GTIN Mod-10 checksum" in report.errors[0].message
