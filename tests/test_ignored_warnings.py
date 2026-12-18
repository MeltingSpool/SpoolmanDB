"""Tests for ignored warnings feature."""

import json
import pytest

from scripts.lib.ignored_warnings import (
    load_ignored_warnings,
    load_ignored_warnings_list,
    add_ignored_warning,
    remove_ignored_warning,
    list_ignored_warnings,
    is_warning_ignored,
)


@pytest.fixture
def temp_catalog(tmp_path):
    """Create a temporary catalog structure."""
    root = tmp_path / "catalog"
    root.mkdir()
    (root / "filaments").mkdir()
    (root / "docs").mkdir()
    return root


class TestIgnoredWarningsFile:
    def test_load_empty_file(self, temp_catalog):
        """Load empty ignored_warnings.json file."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        ignored = load_ignored_warnings(temp_catalog)
        assert ignored == {"duplicates": [], "warnings": []}

    def test_load_missing_file(self, temp_catalog):
        """Missing file should return empty config (no ignored warnings)."""
        ignored = load_ignored_warnings(temp_catalog)
        assert ignored == {"duplicates": [], "warnings": []}

    def test_load_malformed_json(self, temp_catalog):
        """Malformed JSON should raise ValueError."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text("invalid json")
        with pytest.raises(ValueError, match="Failed to load ignored_warnings.json"):
            load_ignored_warnings(temp_catalog)

    def test_load_ignored_warnings_list(self, temp_catalog):
        """Should return the list of warning dicts, ignoring a malformed file."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {"message": "test", "reason": "test", "file": "f1.json", "location": ""},
                        {"message": "test2", "reason": "test2", "file": "f2.json", "location": ""},
                    ],
                }
            )
        )
        assert load_ignored_warnings_list(temp_catalog) == [
            {"message": "test", "reason": "test", "file": "f1.json", "location": ""},
            {"message": "test2", "reason": "test2", "file": "f2.json", "location": ""},
        ]
        (temp_catalog / "docs" / "ignored_warnings.json").write_text("invalid json")
        assert load_ignored_warnings_list(temp_catalog) == []


class TestAddIgnoredWarning:
    def test_add_warning(self, temp_catalog):
        """Should add a warning to the ignore list."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        add_ignored_warning(
            temp_catalog,
            "gtin",
            "Duplicate GTIN '123456789' found",
            "filaments/test.json",
            "Test reason",
        )
        warnings = list_ignored_warnings(temp_catalog)
        assert len(warnings) == 1
        warning = list(warnings.values())[0]
        assert warning["message"] == "Duplicate GTIN '123456789' found"
        assert warning["file"] == "filaments/test.json"
        assert warning["reason"] == "Test reason"

    def test_add_warning_creates_file(self, temp_catalog):
        """Should create the file if it doesn't exist."""
        add_ignored_warning(
            temp_catalog,
            "gtin",
            "Duplicate GTIN '123456789' found",
            "filaments/test.json",
            "Test reason",
        )
        assert (temp_catalog / "docs" / "ignored_warnings.json").exists()
        warnings = list_ignored_warnings(temp_catalog)
        assert len(warnings) == 1

    def test_add_warning_duplicate_ignored(self, temp_catalog):
        """Adding the same warning twice should not create duplicates."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        add_ignored_warning(
            temp_catalog,
            "gtin",
            "Duplicate GTIN '123456789' found",
            "filaments/test.json",
            "Test reason",
        )
        add_ignored_warning(
            temp_catalog,
            "gtin",
            "Duplicate GTIN '123456789' found",
            "filaments/test.json",
            "Test reason",
        )
        warnings = list_ignored_warnings(temp_catalog)
        assert len(warnings) == 1


class TestRemoveIgnoredWarning:
    def test_remove_existing_warning(self, temp_catalog):
        """Should remove an existing warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {
                            "message": "test",
                            "reason": "test",
                            "file": "filaments/test.json",
                            "location": "",
                        }
                    ],
                }
            )
        )
        result = remove_ignored_warning(temp_catalog, "test", "filaments/test.json", "")
        assert result is True
        assert len(list_ignored_warnings(temp_catalog)) == 0

    def test_remove_nonexistent_warning(self, temp_catalog):
        """Should return False for non-existent warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        result = remove_ignored_warning(temp_catalog, "nonexistent", "test.json", "")
        assert result is False

    def test_remove_with_location(self, temp_catalog):
        """Should remove warning with location."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {
                            "message": "test",
                            "reason": "test",
                            "file": "filaments/test.json",
                            "location": "filaments[0]",
                        }
                    ],
                }
            )
        )
        result = remove_ignored_warning(temp_catalog, "test", "filaments/test.json", "filaments[0]")
        assert result is True


class TestListIgnoredWarnings:
    def test_list_empty(self, temp_catalog):
        """Should return empty dict when no warnings."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        warnings = list_ignored_warnings(temp_catalog)
        assert warnings == {}

    def test_list_with_warnings(self, temp_catalog):
        """Should return all warnings."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {
                            "message": "test1",
                            "reason": "test1",
                            "file": "filaments/test.json",
                            "location": "",
                        },
                        {
                            "message": "test2",
                            "reason": "test2",
                            "file": "filaments/test.json",
                            "location": "",
                        },
                    ],
                }
            )
        )
        warnings = list_ignored_warnings(temp_catalog)
        assert len(warnings) == 2


class TestIsWarningIgnored:
    def test_ignored_warning(self, temp_catalog):
        """Should return True for ignored warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {
                            "message": "test message",
                            "reason": "test",
                            "file": "filaments/test.json",
                            "location": "",
                        }
                    ],
                }
            )
        )
        assert is_warning_ignored(
            "gtin", "test message", "filaments/test.json", "", load_ignored_warnings_list(temp_catalog)
        )

    def test_not_ignored_warning(self, temp_catalog):
        """Should return False for non-ignored warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        assert not is_warning_ignored(
            "gtin", "test message", "filaments/test.json", "", load_ignored_warnings_list(temp_catalog)
        )

    def test_ignored_warning_with_location(self, temp_catalog):
        """Should match location when checking ignored warnings."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {
                            "message": "test",
                            "reason": "test",
                            "file": "filaments/test.json",
                            "location": "filaments[0]",
                        }
                    ],
                }
            )
        )
        assert is_warning_ignored(
            "gtin", "test", "filaments/test.json", "filaments[0]", load_ignored_warnings_list(temp_catalog)
        )
        assert not is_warning_ignored(
            "gtin", "test", "filaments/test.json", "filaments[1]", load_ignored_warnings_list(temp_catalog)
        )
