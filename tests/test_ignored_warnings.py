"""Tests for ignored warnings feature."""

import json
import pytest

from scripts.lib.ignored_warnings import (
    load_ignored_ids,
    load_ignored_warnings,
    add_ignored_warning,
    remove_ignored_warning,
    list_ignored_warnings,
    warning_key,
)


@pytest.fixture
def temp_catalog(tmp_path):
    """Create a temporary catalog structure."""
    root = tmp_path / "catalog"
    root.mkdir()
    (root / "filaments").mkdir()
    (root / "docs").mkdir()
    return root


class TestWarningKey:
    def test_same_warning_same_key(self):
        """Same warning message should produce the same key."""
        key1 = warning_key("gtin", "Duplicate GTIN '123456789' found")
        key2 = warning_key("gtin", "Duplicate GTIN '123456789' found")
        assert key1 == key2

    def test_different_warning_different_key(self):
        """Different warning messages should produce different keys."""
        key1 = warning_key("gtin", "Duplicate GTIN '123456789' found")
        key2 = warning_key("gtin", "Duplicate GTIN '987654321' found")
        assert key1 != key2

    def test_different_warning_type_different_key(self):
        """Same message but different warning type should produce different keys."""
        key1 = warning_key("gtin", "Duplicate GTIN '123456789' found")
        key2 = warning_key("name", "Duplicate GTIN '123456789' found")
        assert key1 != key2

    def test_key_format(self):
        """Key should be in type:message format."""
        key_value = warning_key("test", "test message")
        assert key_value == "test:test message"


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

    def test_load_ignored_ids(self, temp_catalog):
        """Should return the set of warning IDs, ignoring a malformed file."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps(
                {
                    "duplicates": [],
                    "warnings": [
                        {"id": "hash1", "message": "test", "reason": "test"},
                        {"id": "hash2", "message": "test2", "reason": "test2"},
                    ],
                }
            )
        )
        assert load_ignored_ids(temp_catalog) == {"hash1", "hash2"}
        (temp_catalog / "docs" / "ignored_warnings.json").write_text("invalid json")
        assert load_ignored_ids(temp_catalog) == set()


class TestAddIgnoredWarning:
    def test_add_warning(self, temp_catalog):
        """Should add a warning to the ignore list."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        wh = add_ignored_warning(
            temp_catalog,
            "gtin",
            "Duplicate GTIN '123456789' found",
            "Test reason",
        )
        assert wh == "gtin:Duplicate GTIN '123456789' found"
        assert wh in load_ignored_ids(temp_catalog)

    def test_add_warning_creates_file(self, temp_catalog):
        """Should create the file if it doesn't exist."""
        wh = add_ignored_warning(
            temp_catalog,
            "gtin",
            "Duplicate GTIN '123456789' found",
            "Test reason",
        )
        assert (temp_catalog / "docs" / "ignored_warnings.json").exists()
        assert wh in load_ignored_ids(temp_catalog)


class TestRemoveIgnoredWarning:
    def test_remove_existing_warning(self, temp_catalog):
        """Should remove an existing warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"duplicates": [], "warnings": [{"id": "gtin:test", "message": "test", "reason": "test"}]})
        )
        result = remove_ignored_warning(temp_catalog, "gtin:test")
        assert result is True
        assert "gtin:test" not in load_ignored_ids(temp_catalog)

    def test_remove_nonexistent_warning(self, temp_catalog):
        """Should return False for non-existent warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))
        result = remove_ignored_warning(temp_catalog, "nonexistent")
        assert result is False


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
                        {"id": "gtin:test1", "message": "test1", "reason": "test1"},
                        {"id": "gtin:test2", "message": "test2", "reason": "test2"},
                    ],
                }
            )
        )
        warnings = list_ignored_warnings(temp_catalog)
        assert len(warnings) == 2
        assert "gtin:test1" in warnings
        assert "gtin:test2" in warnings
