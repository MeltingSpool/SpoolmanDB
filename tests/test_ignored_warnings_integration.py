"""Integration tests for ignored warnings feature with validate.py."""

import json
import pytest
from pathlib import Path
import sys

sys.path.insert(0, "/Users/queengooborg/Developer/git/SpoolmanDB")

from scripts.lib.data_semantics import check_source_data_semantics
from scripts.lib.ignored_warnings import compute_warning_hash


class TestIgnoredWarningsIntegration:
    """Test that ignored warnings actually filter out validator warnings."""

    def test_duplicate_gtin_ignored(self, tmp_path):
        """Duplicate GTIN warning should be ignored when in ignored_warnings.json."""
        filaments_dir = tmp_path / "filaments"
        materials_file = tmp_path / "materials.json"
        docs_dir = tmp_path / "docs"

        filaments_dir.mkdir()
        docs_dir.mkdir()

        # Create materials.json
        materials_file.write_text(json.dumps([{"material": "PLA", "density": 1.24}]))

        # Create two filament files with same GTIN (triggers warning)
        fil1 = {
            "manufacturer": "BrandA",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Red", "hex": "FF0000", "eans": ["4006381333931"]}],
                }
            ],
        }
        fil2 = {
            "manufacturer": "BrandB",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Red", "hex": "FF0000", "eans": ["4006381333931"]}],
                }
            ],
        }
        (filaments_dir / "f1.json").write_text(json.dumps(fil1))
        (filaments_dir / "f2.json").write_text(json.dumps(fil2))

        # First, verify warning is produced without ignored_warnings.json
        errors, warnings = check_source_data_semantics(filaments_dir, materials_file)
        assert len(warnings) == 1
        assert "Duplicate GTIN" in warnings[0]

        # Compute hash of the warning message
        warning_msg = warnings[0]
        warning_hash = compute_warning_hash("semantics", warning_msg)

        # Create ignored_warnings.json with this warning (new array format)
        (docs_dir / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "groups": [],
                    "warnings": [
                        {
                            "id": warning_hash,
                            "message": warning_msg,
                            "reason": "Test: duplicate GTIN is intentional",
                            "source": "http://example.com",
                        }
                    ],
                }
            )
        )

        # Verify warning is now ignored
        errors2, warnings2 = check_source_data_semantics(
            filaments_dir,
            materials_file,
            ignored_warnings_root=tmp_path,
        )
        assert len(warnings2) == 0

    def test_other_warnings_not_ignored(self, tmp_path):
        """Other warnings should still be shown when one is ignored."""
        filaments_dir = tmp_path / "filaments"
        materials_file = tmp_path / "materials.json"
        docs_dir = tmp_path / "docs"

        filaments_dir.mkdir()
        docs_dir.mkdir()

        # Create materials.json
        materials_file.write_text(json.dumps([{"material": "PLA", "density": 1.24}]))

        # Create two filament files with same valid GTIN (triggers duplicate warning)
        # and one file with a different invalid GTIN
        fil1 = {
            "manufacturer": "BrandA",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Red", "hex": "FF0000", "eans": ["4006381333931"]}],  # valid GTIN
                }
            ],
        }
        fil2 = {
            "manufacturer": "BrandB",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Blue", "hex": "0000FF", "eans": ["4006381333931"]}],  # same GTIN (duplicate)
                }
            ],
        }
        fil3 = {
            "manufacturer": "BrandC",
            "filaments": [
                {
                    "name": "PLA {color_name}",
                    "material": "PLA",
                    "colors": [{"name": "Green", "hex": "00FF00", "eans": ["4006381333930"]}],  # invalid checksum
                }
            ],
        }
        (filaments_dir / "f1.json").write_text(json.dumps(fil1))
        (filaments_dir / "f2.json").write_text(json.dumps(fil2))
        (filaments_dir / "f3.json").write_text(json.dumps(fil3))

        # Compute hash of duplicate GTIN warning only
        errors1, warnings1 = check_source_data_semantics(filaments_dir, materials_file)
        # We should have 1 warning (duplicate GTIN) and 1 error (invalid checksum)
        assert len(warnings1) == 1
        assert "Duplicate GTIN" in warnings1[0]
        dup_warning_hash = compute_warning_hash("semantics", warnings1[0])

        # Create ignored_warnings.json with only the duplicate GTIN warning ignored
        (docs_dir / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "groups": [],
                    "warnings": [
                        {
                            "id": dup_warning_hash,
                            "message": warnings1[0],
                            "reason": "Test: duplicate GTIN is intentional",
                            "source": "http://example.com",
                        }
                    ],
                }
            )
        )

        # Run with ignored_warnings_root
        errors2, warnings2 = check_source_data_semantics(
            filaments_dir,
            materials_file,
            ignored_warnings_root=tmp_path,
        )

        # Duplicate GTIN warning should be ignored
        assert len(warnings2) == 0

        # But the invalid GTIN checksum error should still be there
        assert len(errors2) == 1
        assert "Invalid GTIN Mod-10 checksum" in errors2[0]
