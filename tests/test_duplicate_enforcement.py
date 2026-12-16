"""Duplicate-candidate enforcement: the review guard and the audits built on it."""

import json

import pytest

from scripts.audit_duplicates import audit_all, audit_brand
from scripts.lib.duplicate_catalog import candidate_groups, catalog_records
from scripts.lib.duplicate_guard import check_duplicate_candidates


@pytest.fixture
def duplicate_catalog(tmp_path):
    (tmp_path / "filaments").mkdir()
    (tmp_path / "docs").mkdir()
    definition = {
        "name": "PETG {color_name}",
        "material": "PETG",
        "density": 1.27,
        "weights": [{"weight": 1000, "spool_type": "plastic"}],
        "diameters": [1.75],
        "colors": [{"name": "Black", "hex": "888888"}],
    }
    (tmp_path / "filaments/acme.json").write_text(
        json.dumps(
            {
                "manufacturer": "Acme",
                "filaments": [
                    definition,
                    {**definition, "name": "Acme PETG {color_name}"},
                ],
            }
        )
    )
    (tmp_path / "docs/ignored_warnings.json").write_text(json.dumps({"duplicates": [], "warnings": []}))

    return tmp_path


def group_ids(root):
    """The fixture's single candidate group: its id and its members' record ids."""
    gid, rows = next(iter(candidate_groups(catalog_records(root)).items()))
    return gid, [row["record"]["id"] for row in rows]


def confirm_nonduplicate(root, ids, reason="Reviewed distinct products"):
    (root / "docs/ignored_warnings.json").write_text(
        json.dumps({"duplicates": [{"ids": ids, "reason": reason}], "warnings": []})
    )


def add_duplicate(root, template="PETG ({color_name})"):
    """Append another same-identity filament under a different name template."""
    source = root / "filaments/acme.json"
    data = json.loads(source.read_text())
    data["filaments"].append({**data["filaments"][0], "name": template})
    source.write_text(json.dumps(data))


def test_unresolved_candidate_is_an_error(duplicate_catalog):
    errors = check_duplicate_candidates(duplicate_catalog)
    assert len(errors) == 1
    assert "Unresolved" in errors[0]


def test_exact_exemption_passes(duplicate_catalog):
    gid, ids = group_ids(duplicate_catalog)
    confirm_nonduplicate(duplicate_catalog, ids)
    assert check_duplicate_candidates(duplicate_catalog) == []


def test_new_member_does_not_inherit_exemption(duplicate_catalog):
    gid, ids = group_ids(duplicate_catalog)
    confirm_nonduplicate(duplicate_catalog, ids)
    add_duplicate(duplicate_catalog)
    errors = check_duplicate_candidates(duplicate_catalog)
    assert len(errors) == 1


def test_malformed_exemption_fails_closed(duplicate_catalog):
    (duplicate_catalog / "docs/ignored_warnings.json").write_text(
        '{"duplicates":[{"manufacturer":"Acme"}],"warnings":[]}'
    )
    assert check_duplicate_candidates(duplicate_catalog)


def test_catalog_records_use_compiler_json_semantics(duplicate_catalog):
    # A duplicated JSON key parses the way the compiler parses it: the last wins.
    source = duplicate_catalog / "filaments/acme.json"
    source.write_text(source.read_text().replace('"density": 1.27', '"density": 1.27, "bed_temp": 70, "bed_temp": 80'))
    assert catalog_records(duplicate_catalog)[0]["record"]["bed_temp"] == 80


def test_auditor_skips_only_reviewed_exact_group(duplicate_catalog):
    gid, ids = group_ids(duplicate_catalog)
    confirm_nonduplicate(duplicate_catalog, ids)
    assert audit_brand(duplicate_catalog, "acme")["groups"] == []
    add_duplicate(duplicate_catalog)
    assert len(audit_brand(duplicate_catalog, "acme")["groups"]) == 1


def test_full_audit_reports_unresolved(duplicate_catalog):
    report = audit_all(duplicate_catalog)
    assert report["summary"]["unresolved"] == 1


def test_full_audit_reports_not_duplicate(duplicate_catalog):
    gid, ids = group_ids(duplicate_catalog)
    confirm_nonduplicate(duplicate_catalog, ids)
    report = audit_all(duplicate_catalog)
    assert report["summary"] == {
        "sources": 1,
        "records": 2,
        "candidates": 1,
        "not_duplicates": 1,
        "unresolved": 0,
    }
