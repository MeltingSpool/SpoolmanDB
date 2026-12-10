import importlib
import json

import pytest

from scripts.audit_duplicates import audit_all


@pytest.fixture
def duplicate_catalog(tmp_path):
    (tmp_path / "filaments").mkdir()
    (tmp_path / "contracts").mkdir()
    definition = {
        "name": "PETG {color_name}",
        "material": "PETG",
        "density": 1.27,
        "weights": [{"weight": 1000, "spool_type": "plastic"}],
        "diameters": [1.75],
        "colors": [{"name": "Black", "hex": "000000"}],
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
    (tmp_path / "contracts/not_duplicates.json").write_text(json.dumps({"version": 1, "groups": {}}))

    return tmp_path


def check(root):
    guard = importlib.import_module("scripts.lib.duplicate_guard")
    return guard.check_duplicate_candidates(root)


def test_existing_candidate_fails_full_enforcement(duplicate_catalog):
    root = duplicate_catalog
    errors, warnings = check(root)
    assert len(errors) == 1
    assert warnings == []


def test_head_only_candidate_fails_full_enforcement(duplicate_catalog):
    root = duplicate_catalog
    assert len(check(root)[0]) == 1


def test_exact_not_duplicate_membership_passes(duplicate_catalog):
    root = duplicate_catalog
    catalog = importlib.import_module("scripts.lib.duplicate_catalog")
    gid, rows = next(iter(catalog.candidate_groups(catalog.catalog_records(root)).items()))
    ids = [row["record"]["id"] for row in rows]
    (root / "contracts/not_duplicates.json").write_text(
        json.dumps(
            {
                "version": 1,
                "groups": {
                    gid: {
                        "ids": ids,
                        "reason": "Reviewed distinct products",
                        "ref": "evidence",
                        "source": "a" * 40,
                    }
                },
            }
        )
    )
    assert check(root) == ([], [])


def test_new_member_does_not_inherit_not_duplicate_membership(duplicate_catalog):
    root = duplicate_catalog
    catalog = importlib.import_module("scripts.lib.duplicate_catalog")
    gid, rows = next(iter(catalog.candidate_groups(catalog.catalog_records(root)).items()))
    ids = [row["record"]["id"] for row in rows]
    (root / "contracts/not_duplicates.json").write_text(
        json.dumps(
            {
                "version": 1,
                "groups": {
                    gid: {
                        "ids": ids,
                        "reason": "Reviewed distinct products",
                        "ref": "evidence",
                        "source": "a" * 40,
                    }
                },
            }
        )
    )
    source = root / "filaments/acme.json"
    data = json.loads(source.read_text())
    data["filaments"].append(
        {
            **data["filaments"][0],
            "name": "PETG ({color_name})",
        }
    )
    source.write_text(json.dumps(data))
    assert check(root)[0]


def test_full_audit_reports_unresolved(duplicate_catalog):
    root = duplicate_catalog
    report = audit_all(root)
    assert report["summary"]["unresolved"] == 1


def test_full_audit_reports_not_duplicate(duplicate_catalog):
    root = duplicate_catalog
    catalog = importlib.import_module("scripts.lib.duplicate_catalog")
    gid, rows = next(iter(catalog.candidate_groups(catalog.catalog_records(root)).items()))
    ids = [row["record"]["id"] for row in rows]
    (root / "contracts/not_duplicates.json").write_text(
        json.dumps(
            {
                "version": 1,
                "groups": {
                    gid: {
                        "ids": ids,
                        "reason": "Reviewed distinct products",
                        "ref": "evidence",
                        "source": "a" * 40,
                    }
                },
            }
        )
    )
    report = audit_all(root)
    assert report["summary"] == {
        "sources": 1,
        "records": 2,
        "candidates": 1,
        "not_duplicates": 1,
        "unresolved": 0,
    }
