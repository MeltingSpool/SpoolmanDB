"""Tests for the validator with ignored warnings."""

import io
from contextlib import redirect_stdout

from scripts.lib.data_semantics import check_colors, check_filament_name, check_numbers
from scripts.lib.ignored_warnings import compute_warning_hash
from scripts.validate import Report, _print_file_section


class TestValidateIgnoredWarnings:
    """Test that the validator correctly filters ignored warnings."""

    def test_check_colors_produces_warnings(self, tmp_path):
        """Pure CSS color warnings should be producible."""
        filament = {
            "name": "Test {color_name}",
            "material": "PLA",
            "colors": [{"name": "Red", "hex": "ff0000"}],
        }

        errors, warnings = check_colors(filament)
        assert len(warnings) == 1
        assert "pure CSS value" in warnings[0][1]

    def test_check_numbers_produces_warnings(self, tmp_path):
        """Density out-of-band warnings should be producible."""
        filament = {
            "name": "Test Filament",
            "material": "ABS",
            "density": 1.24,
        }

        errors, warnings = check_numbers(filament)
        assert len(warnings) == 1
        assert "outside the usual" in warnings[0][1]

    def test_check_filament_name_produces_warnings(self, tmp_path):
        """Name repeating material warnings should be producible."""
        errors, warnings = check_filament_name("PLA+ Red", "PLA+", "Test", 1)
        assert len(warnings) == 1
        assert "repeats the material name" in warnings[0][1]

    def test_ignored_warnings_are_filtered_from_output(self, tmp_path):
        """Warnings whose hash is ignored should not be rendered."""
        warnings = [
            ("Warning 1", "hint1"),
            ("Warning 2", "hint2"),
            ("Warning 3", "hint3"),
        ]

        # Ignore warnings 1 and 3
        ignored_ids = {compute_warning_hash("test", w[0]) for w in (warnings[0], warnings[2])}

        report = Report(ignored_ids)
        for message, hint in warnings:
            report.add("warning", "test", "test_file", message, "", hint)
        assert report.ignored_count == 2

        # Capture output
        output = io.StringIO()
        with redirect_stdout(output):
            _print_file_section("test_file", report.warnings)

        output_text = output.getvalue()

        # Only warning 2 should appear in output
        assert "Warning 1" not in output_text
        assert "Warning 2" in output_text
        assert "Warning 3" not in output_text
