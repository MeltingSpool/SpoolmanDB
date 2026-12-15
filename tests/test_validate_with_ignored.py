"""Tests for validate.py with ignored warnings."""

import json
import pytest
from pathlib import Path
import sys
import io
from contextlib import redirect_stdout
sys.path.insert(0, '/Users/queengooborg/Developer/git/SpoolmanDB')

from scripts.validate import check_colors, check_numbers, check_filament_name, print_findings
from scripts.lib.ignored_warnings import compute_warning_hash


class TestValidateIgnoredWarnings:
    """Test that validate.py correctly filters ignored warnings."""

    def test_check_colors_produces_warnings(self, tmp_path):
        """Pure CSS color warnings should be producible."""
        filament = {
            "name": "Test {color_name}",
            "material": "PLA",
            "colors": [{"name": "Red", "hex": "ff0000"}],
        }

        errors, warnings = check_colors(filament)
        assert len(warnings) == 1
        assert "pure CSS value" in warnings[0][0]

    def test_check_numbers_produces_warnings(self, tmp_path):
        """Density out-of-band warnings should be producible."""
        filament = {
            "name": "Test Filament",
            "material": "ABS",
            "density": 1.24,
        }

        errors, warnings = check_numbers(filament)
        assert len(warnings) == 1
        assert "outside the usual" in warnings[0][0]

    def test_check_filament_name_produces_warnings(self, tmp_path):
        """Name repeating material warnings should be producible."""
        errors, warnings = check_filament_name("PLA+ Red", "PLA+", "Test", 1)
        assert len(warnings) == 1
        assert "repeats the material name" in warnings[0][0]

    def test_print_findings_filters_warnings(self, tmp_path):
        """print_findings should filter warnings based on ignored_ids."""
        errors = []
        warnings = [
            ("Warning 1", "hint1"),
            ("Warning 2", "hint2"),
            ("Warning 3", "hint3"),
        ]

        # Compute hashes
        hashes = {
            compute_warning_hash("test", w[0]): w[0] for w in warnings
        }

        # Ignore warnings 1 and 3
        ignored_ids = {list(hashes.keys())[0], list(hashes.keys())[2]}

        # Capture output
        output = io.StringIO()
        with redirect_stdout(output):
            result = print_findings("test", "test_file", errors, warnings, ignored_ids)

        output_text = output.getvalue()

        # Only warning 2 should appear in output
        assert "Warning 1" not in output_text
        assert "Warning 2" in output_text
        assert "Warning 3" not in output_text
        assert not result  # No errors, so returns False
