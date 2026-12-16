"""Tests for the validator with ignored warnings."""

import io
from contextlib import redirect_stdout

from scripts.lib.ignored_warnings import compute_warning_hash
from scripts.validate import Finding, Report, _print_file_section


def test_ignored_warnings_are_filtered_from_output():
    """Warnings whose hash is ignored should not be rendered."""
    messages = ["Warning 1", "Warning 2", "Warning 3"]

    # Ignore warnings 1 and 3
    ignored_ids = {compute_warning_hash("test", message) for message in (messages[0], messages[2])}

    report = Report(ignored_ids)
    report.add_many([Finding("warning", "test", "test_file", message) for message in messages])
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
