"""Tests for ignored warnings feature."""

import json
import pytest
from pathlib import Path
import sys
sys.path.insert(0, '/Users/queengooborg/Developer/git/SpoolmanDB')

from scripts.lib.ignored_warnings import (
    compute_warning_hash,
    get_ignored_warning_ids,
    load_ignored_warnings,
    create_ignored_warning_entry,
    add_ignored_warning,
    remove_ignored_warning,
    list_ignored_warnings,
)


@pytest.fixture
def temp_catalog(tmp_path):
    """Create a temporary catalog structure."""
    root = tmp_path / "catalog"
    root.mkdir()
    (root / "filaments").mkdir()
    (root / "docs").mkdir()
    return root


class TestComputeWarningHash:
    def test_same_warning_same_hash(self):
        """Same warning message should produce the same hash."""
        hash1 = compute_warning_hash("semantics", "Duplicate GTIN '123456789' found")
        hash2 = compute_warning_hash("semantics", "Duplicate GTIN '123456789' found")
        assert hash1 == hash2

    def test_different_warning_different_hash(self):
        """Different warning messages should produce different hashes."""
        hash1 = compute_warning_hash("semantics", "Duplicate GTIN '123456789' found")
        hash2 = compute_warning_hash("semantics", "Duplicate GTIN '987654321' found")
        assert hash1 != hash2

    def test_different_warning_type_different_hash(self):
        """Same message but different warning type should produce different hashes."""
        hash1 = compute_warning_hash("semantics", "Duplicate GTIN '123456789' found")
        hash2 = compute_warning_hash("name", "Duplicate GTIN '123456789' found")
        assert hash1 != hash2

    def test_hash_length(self):
        """Hash should be a SHA256 hex digest (64 characters)."""
        hash_value = compute_warning_hash("test", "test message")
        assert len(hash_value) == 64
        assert all(c in '0123456789abcdef' for c in hash_value)


class TestIgnoredWarningsFile:
    def test_load_empty_file(self, temp_catalog):
        """Load empty ignored_warnings.json file."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"version": 1, "warnings": {}})
        )
        ignored = load_ignored_warnings(temp_catalog)
        assert ignored == {"version": 1, "warnings": {}}

    def test_load_missing_file(self, temp_catalog):
        """Missing file should return empty config (no ignored warnings)."""
        ignored = load_ignored_warnings(temp_catalog)
        assert ignored == {"version": 1, "warnings": {}}

    def test_load_invalid_version(self, temp_catalog):
        """Invalid version should raise ValueError."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"version": 2, "warnings": {}})
        )
        with pytest.raises(ValueError, match="ignored_warnings.json must have version 1"):
            load_ignored_warnings(temp_catalog)

    def test_load_malformed_json(self, temp_catalog):
        """Malformed JSON should raise ValueError."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text("invalid json")
        with pytest.raises(ValueError, match="Failed to load ignored_warnings.json"):
            load_ignored_warnings(temp_catalog)

    def test_get_ignored_warning_ids(self):
        """Should return set of warning IDs."""
        ignored = {
            "version": 1,
            "warnings": {
                "hash1": {"message": "test", "source": "test", "reason": "test"},
                "hash2": {"message": "test2", "source": "test2", "reason": "test2"},
            },
        }
        ids = get_ignored_warning_ids(ignored)
        assert ids == {"hash1", "hash2"}

    def test_create_ignored_warning_entry(self):
        """Should create a proper entry."""
        entry = create_ignored_warning_entry(
            "test_hash", "test message", "http://example.com", "Test reason"
        )
        assert entry == {
            "message": "test message",
            "source": "http://example.com",
            "reason": "Test reason",
        }


class TestAddIgnoredWarning:
    def test_add_warning(self, temp_catalog):
        """Should add a warning to the ignore list."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"version": 1, "warnings": {}})
        )
        wh = add_ignored_warning(
            temp_catalog,
            "semantics",
            "Duplicate GTIN '123456789' found",
            "Test reason",
            "http://example.com",
        )
        assert len(wh) == 64  # SHA256 hash length
        assert wh in get_ignored_warning_ids(load_ignored_warnings(temp_catalog))

    def test_add_warning_creates_file(self, temp_catalog):
        """Should create the file if it doesn't exist."""
        wh = add_ignored_warning(
            temp_catalog,
            "semantics",
            "Duplicate GTIN '123456789' found",
            "Test reason",
            "http://example.com",
        )
        assert (temp_catalog / "docs" / "ignored_warnings.json").exists()
        assert wh in get_ignored_warning_ids(load_ignored_warnings(temp_catalog))


class TestRemoveIgnoredWarning:
    def test_remove_existing_warning(self, temp_catalog):
        """Should remove an existing warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"version": 1, "warnings": {"hash1": {"message": "test", "source": "test", "reason": "test"}}})
        )
        result = remove_ignored_warning(temp_catalog, "hash1")
        assert result is True
        assert "hash1" not in get_ignored_warning_ids(load_ignored_warnings(temp_catalog))

    def test_remove_nonexistent_warning(self, temp_catalog):
        """Should return False for non-existent warning."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"version": 1, "warnings": {}})
        )
        result = remove_ignored_warning(temp_catalog, "nonexistent")
        assert result is False


class TestListIgnoredWarnings:
    def test_list_empty(self, temp_catalog):
        """Should return empty dict when no warnings."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({"version": 1, "warnings": {}})
        )
        warnings = list_ignored_warnings(temp_catalog)
        assert warnings == {}

    def test_list_with_warnings(self, temp_catalog):
        """Should return all warnings."""
        (temp_catalog / "docs" / "ignored_warnings.json").write_text(
            json.dumps({
                "version": 1,
                "warnings": {
                    "hash1": {"message": "test1", "source": "test1", "reason": "test1"},
                    "hash2": {"message": "test2", "source": "test2", "reason": "test2"},
                },
            })
        )
        warnings = list_ignored_warnings(temp_catalog)
        assert len(warnings) == 2
        assert "hash1" in warnings
        assert "hash2" in warnings
