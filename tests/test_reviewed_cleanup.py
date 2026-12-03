"""Reviewed cleanups: exact mappings and removals that no automatic rule can prove."""

import copy
import json
import subprocess

import pytest

from scripts import rename_migration, reviewed_cleanup
from scripts.compile_id_baseline import check_baseline_manifest_detailed, compile_current_id_manifest
from scripts.lib.duplicate_catalog import catalog_records
from scripts.lib.retired_ids import cleanup_changes, load_cleanup, load_contract

AUDIT = "docs/audits/2026-12-01-cleanup.json"
URL = "https://example.org/review"
P = "acme_pla_{}_1000_175_p"


def group(name, colors, material="PLA", **extra):
    return {"name": name, "material": material, "density": 1.24,
            "weights": [{"weight": 1000, "spool_type": "plastic"}], "diameters": [1.75],
            "colors": [{"name": color, "hex": "000000"} for color in colors], **extra}


BEFORE = [
    group("PLA {color_name}", ["Black"]),           # rule-valid rename
    group("PLA+ {color_name}", ["White"]),          # PLA -> PLA+ is no refinement
    group("Basic {color_name}", ["Red", "Crimson"]),  # two names for one product
    group("Old {color_name}", ["Blue"]),            # discontinued
    group("Flex {color_name}", ["Gray"]),           # untouched
]
AFTER = [
    group("{color_name}", ["Black"]),
    group("{color_name}", ["White"], "PLA+"),
    group("Plain {color_name}", ["Red"]),
    group("Flex {color_name}", ["Gray"]),
]
DECISIONS = {
    "approved": True,
    "notes": {"plus": "The manufacturer lists it as PLA+.", "merge": "One product under two names.",
              "gone": "Discontinued."},
    "pairs": {P.format("plablack"): P.format("black")},
    "cleanup": {P.format("pla+white"): ["acme_pla+_white_1000_175_p", "plus"],
                P.format("basicred"): [P.format("plainred"), "merge"],
                P.format("basiccrimson"): [P.format("plainred"), "merge"]},
    "removed": {P.format("oldblue"): "gone"},
}


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root):
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "x")
    return git(root, "rev-parse", "HEAD")


def write_source(root, groups):
    (root / "filaments" / "acme.json").write_text(json.dumps({"manufacturer": "Acme", "filaments": groups}))


def write_registry(root, retired):
    (root / "contracts" / "retired_ids.json").write_text(json.dumps({"version": 1, "retired": retired}))


def sync_baseline(root):
    manifest, errors = compile_current_id_manifest(root / "filaments")
    assert not errors
    (root / "contracts" / "compiled_id_baseline.json").write_text(
        json.dumps({"version": 1, "count": len(manifest), "manifest": manifest}))


@pytest.fixture
def repo(tmp_path):
    for path in ("filaments", "contracts", "docs/audits"):
        (tmp_path / path).mkdir(parents=True)
    git(tmp_path, "init", "-q")
    write_source(tmp_path, BEFORE)
    write_registry(tmp_path, {})
    sync_baseline(tmp_path)
    commit(tmp_path)
    write_source(tmp_path, AFTER)
    return tmp_path


def run(root, decisions=DECISIONS, *extra, audit=AUDIT, base="HEAD"):
    path = root / ".git" / "decisions.json"
    path.write_text(json.dumps(decisions))
    return reviewed_cleanup.main(["--base-ref", base, "--decisions", str(path), "--audit", audit,
                                  "--ref", URL, "--source", "b" * 40, *extra], root=root)


def registry(root):
    return json.loads((root / "contracts" / "retired_ids.json").read_text())["retired"]


def edit(root, path, change):
    data = json.loads((root / path).read_text())
    change(data)
    (root / path).write_text(json.dumps(data))


def verify(root, base="HEAD"):
    return reviewed_cleanup.verify_main(root, base, load_contract(base, root, "retired_ids.json", "retired"),
                                        load_contract(None, root, "retired_ids.json", "retired"))


def baseline_errors(root, base="HEAD"):
    base_payload = json.loads(git(root, "show", f"{base}:contracts/compiled_id_baseline.json"))
    return check_baseline_manifest_detailed(
        root / "contracts" / "compiled_id_baseline.json", root / "filaments", base_payload, strict_head_sync=True,
        base_retired=load_contract(base, root, "retired_ids.json", "retired")).all_errors


def changed(**edits):
    return {**copy.deepcopy(DECISIONS), **edits}


def test_apply_accounts_for_every_id_and_passes_ci(repo, capsys):
    assert run(repo) == 0 and registry(repo) == {}           # a dry run writes nothing
    assert run(repo, DECISIONS, "--apply") == 0
    reasons = {old: entry["reason"] for old, entry in registry(repo).items()}
    assert reasons == {P.format("plablack"): "rename", P.format("pla+white"): "cleanup",
                       P.format("basicred"): "cleanup", P.format("basiccrimson"): "cleanup",
                       P.format("oldblue"): "removed"}
    assert registry(repo)[P.format("oldblue")]["replaced_by"] is None
    audit = load_cleanup(AUDIT, repo)
    assert audit["mappings"][P.format("pla+white")]["changes"] == ["material"]
    assert audit["mappings"][P.format("basiccrimson")]["changes"] == ["color"]
    assert verify(repo) == 0 and baseline_errors(repo) == []
    assert "3 cleanup, 1 removed, 1 rename" in capsys.readouterr().out


@pytest.mark.parametrize("decisions, message", [
    (changed(removed={}, notes={k: DECISIONS["notes"][k] for k in ("plus", "merge")}), "without a decision"),
    (changed(removed={P.format("oldblue"): "gone", P.format("flexgray"): "gone"}), "not removed"),
    (changed(removed={P.format("oldblue"): "gone", P.format("plablack"): "gone"}), "more than once"),
    (changed(pairs={P.format("plablack"): "acme_nope"}), "does not exist"),
    (changed(approved=False), "not approved"),
    (changed(removed={P.format("oldblue"): "missing"}), "no reviewed explanation"),
    (changed(notes={**DECISIONS["notes"], "extra": "Unused."}), "unused notes"),
    (changed(notes={**DECISIONS["notes"], "gone": " "}), "needs text"),
    ({**DECISIONS, "surprise": {}}, "require exactly"),
])
def test_bad_decisions_write_nothing(repo, capsys, decisions, message):
    assert run(repo, decisions, "--apply") == 1
    assert message in capsys.readouterr().err
    assert registry(repo) == {} and not (repo / AUDIT).exists()


def test_a_pair_must_pass_an_automatic_rule(repo, capsys):
    cleanup = {k: v for k, v in DECISIONS["cleanup"].items() if k != P.format("pla+white")}
    pairs = {**DECISIONS["pairs"], P.format("pla+white"): "acme_pla+_white_1000_175_p"}
    assert run(repo, changed(pairs=pairs, cleanup=cleanup), "--apply") == 1
    assert "does not refine" in capsys.readouterr().err


def test_rename_cannot_share_its_target_with_a_merge(repo, capsys):
    decisions = changed(cleanup={**DECISIONS["cleanup"],
                                 P.format("basiccrimson"): [P.format("black"), "merge"]})
    assert run(repo, decisions, "--apply") == 1
    assert "must be one-to-one" in capsys.readouterr().err


def test_weight_or_diameter_is_never_a_cleanup():
    old = "acme.json::Acme::PLA {color_name}::PLA Black::PLA::1000::1.75::plastic::False"
    assert cleanup_changes(old, old.replace("::1000::", "::1000.0::").replace("plastic", "cardboard")) == ["spool_type"]
    for new in (old.replace("::1000::", "::500::"), old.replace("::1.75::", "::2.85::")):
        with pytest.raises(ValueError, match="weight or diameter"):
            cleanup_changes(old, new)


def test_unreadable_color_must_be_declared():
    old = "acme.json::Acme::PLA::PLA Black::PLA::1000::1.75::plastic::False"
    assert "color" in cleanup_changes(old, old)


@pytest.mark.parametrize("tamper, message", [
    (lambda a: a["mappings"].pop(P.format("basicred")), "does not review"),
    (lambda a: a["removals"].update({P.format("flexgray"): {"key": "k", "note": "gone"}}), "removals differ"),
    (lambda a: a["mappings"][P.format("pla+white")].update(changes=[]), "declare its exact changes"),
    (lambda a: a["mappings"][P.format("basicred")].update(replaced_by=P.format("black")), "replacement"),
    (lambda a: a["mappings"][P.format("basicred")].update(note="nope"), "no reviewed explanation"),
    (lambda a: a.update(approved="true"), "not approved"),
    (lambda a: a.update(additions=["acme_ghost"]), "did not happen"),
    (lambda a: a.update(changes={P.format("flexgray"): ["density"]}), "did not happen"),
    (lambda a: a.update(rekeys={P.format("flexgray"): ["a", "b"]}), "did not happen"),
    (lambda a: a.update(extra=1), "exact fields"),
])
def test_tampered_audit_fails_ci(repo, capsys, tamper, message):
    assert run(repo, DECISIONS, "--apply") == 0
    edit(repo, AUDIT, tamper)
    results = verify(repo), baseline_errors(repo)
    assert results[0] == 1 or results[1]
    assert message in capsys.readouterr().err + " ".join(results[1])


@pytest.mark.parametrize("groups, section", [
    (AFTER[:3] + [group("Flex {color_name}", ["Gray"], density=1.3)], "changes"),
    (AFTER + [group("New {color_name}", ["Green"])], "additions"),
    (AFTER[:3] + [group("Flex  {color_name}", ["Gray"])], "rekeys"),
])
def test_unlisted_data_change_fails_ci(repo, capsys, groups, section):
    assert run(repo, DECISIONS, "--apply") == 0
    write_source(repo, groups)
    sync_baseline(repo)
    assert verify(repo) == 1
    assert f"unlisted {section}" in capsys.readouterr().err


def test_listed_data_changes_pass_and_must_match_exactly(repo, capsys):
    write_source(repo, AFTER[:3] + [group("Flex {color_name}", ["Gray"], density=1.3),
                                    group("New {color_name}", ["Green"])])
    assert run(repo, DECISIONS, "--apply") == 0
    audit = load_cleanup(AUDIT, repo)
    assert audit["additions"] == [P.format("newgreen")] and audit["changes"] == {P.format("flexgray"): ["density"]}
    assert verify(repo) == 0
    edit(repo, AUDIT, lambda a: a["changes"].update({P.format("flexgray"): ["bed_temp"]}))
    assert verify(repo) == 1
    assert "must be ['density']" in capsys.readouterr().err


def test_metadata_change_on_a_renamed_record_is_listed(repo):
    write_source(repo, [group("{color_name}", ["Black"], density=1.3)] + AFTER[1:])
    assert run(repo, DECISIONS, "--apply") == 0
    assert load_cleanup(AUDIT, repo)["changes"] == {P.format("black"): ["density"]}


def test_registry_without_audit_is_rejected(repo):
    assert run(repo, DECISIONS, "--apply") == 0
    (repo / AUDIT).unlink()
    assert any("must exist" in error for error in baseline_errors(repo))
    assert verify(repo) == 1


@pytest.mark.parametrize("change, message", [
    (lambda e: e.update(replaced_by=P.format("black")), "a removed ID has no replacement"),
    (lambda e: e.update(reason="rename", ref=URL), "only a removed ID may have no replacement"),
    (lambda e: e.update(ref=URL), "invalid cleanup audit path"),
    (lambda e: e.update(ref="docs/audits/../../x.json"), "invalid cleanup audit path"),
    (lambda e: e.update(replaced_by=""), "invalid entry fields"),
])
def test_removed_entry_is_exact(repo, change, message):
    assert run(repo, DECISIONS, "--apply") == 0
    edit(repo, "contracts/retired_ids.json", lambda r: change(r["retired"][P.format("oldblue")]))
    assert any(message in error for error in baseline_errors(repo))


def test_existing_audit_cannot_be_reused_or_rewritten(repo, capsys, monkeypatch):
    assert run(repo, DECISIONS, "--apply") == 0
    commit(repo)
    with pytest.raises(SystemExit):
        run(repo, DECISIONS)
    monkeypatch.setattr(rename_migration, "ROOT", repo)
    monkeypatch.setattr(rename_migration, "REGISTRY_PATH", repo / "contracts" / "retired_ids.json")
    assert rename_migration.verify_main("HEAD", if_renames=True) == 0
    edit(repo, AUDIT, lambda a: a["notes"].update(gone="Another story."))
    assert rename_migration.verify_main("HEAD", if_renames=True) == 1
    assert "historical rename audit differs" in capsys.readouterr().err


def test_ci_entry_point_runs_the_cleanup_check(repo, capsys, monkeypatch):
    assert run(repo, DECISIONS, "--apply") == 0
    monkeypatch.setattr(rename_migration, "ROOT", repo)
    monkeypatch.setattr(rename_migration, "REGISTRY_PATH", repo / "contracts" / "retired_ids.json")
    assert rename_migration.verify_main("HEAD", if_renames=True) == 0
    assert "OK: reviewed cleanup" in capsys.readouterr().out
    write_source(repo, AFTER + [group("New {color_name}", ["Green"])])
    assert rename_migration.verify_main("HEAD", if_renames=True) == 1


def existing(target, old_template, old_name, reason="duplicate"):
    return {"replaced_by": target, "reason": reason, "ref": "#66", "source": "a" * 40,
            "retired_key": f"acme.json::Acme::{old_template}::{old_name}::PLA::1000::1.75::plastic::False"}


@pytest.fixture
def chained(repo):
    """Earlier retirements point at records that the cleanup renames, reclassifies or removes."""
    write_source(repo, BEFORE)
    write_registry(repo, {
        "acme_pla_acmepla+white_1000_175_p": existing(P.format("pla+white"), "Acme PLA+ {color_name}", "Acme PLA+ White"),
        "acme_pla_acmeoldblue_1000_175_p": existing(P.format("oldblue"), "Acme Old {color_name}", "Acme Old Blue"),
        "acme_pla_acmeplablack_1000_175_p": existing(P.format("plablack"), "Acme PLA {color_name}", "Acme PLA Black"),
    })
    commit(repo)
    assert baseline_errors(repo) == []
    write_source(repo, AFTER)
    return repo


def test_existing_retirements_follow_the_cleanup(chained):
    before = registry(chained)
    assert run(chained, DECISIONS, "--apply") == 0
    after = registry(chained)
    targets = {pid: after[pid]["replaced_by"] for pid in before}
    assert targets == {"acme_pla_acmepla+white_1000_175_p": "acme_pla+_white_1000_175_p",
                       "acme_pla_acmeoldblue_1000_175_p": None,
                       "acme_pla_acmeplablack_1000_175_p": P.format("black")}
    for pid in before:
        assert {**after[pid], "replaced_by": None} == {**before[pid], "replaced_by": None}
    assert verify(chained) == 0 and baseline_errors(chained) == []
    commit(chained)                                  # and they keep passing afterwards
    assert baseline_errors(chained) == []


def test_removed_chain_cannot_be_given_a_target_later(chained):
    assert run(chained, DECISIONS, "--apply") == 0
    commit(chained)
    edit(chained, "contracts/retired_ids.json", lambda r: r["retired"]["acme_pla_acmeoldblue_1000_175_p"].update(
        replaced_by=P.format("flexgray")))
    assert any("re-point only when" in error for error in baseline_errors(chained))


def test_existing_retirement_cannot_be_left_or_sent_elsewhere(chained):
    assert run(chained, DECISIONS, "--apply") == 0
    for target in (P.format("pla+white"), P.format("flexgray"), None):
        edit(chained, "contracts/retired_ids.json", lambda r: r["retired"]["acme_pla_acmepla+white_1000_175_p"].update(
            replaced_by=target))
        assert verify(chained) == 1 and baseline_errors(chained)


def test_hop_does_not_excuse_an_identity_that_never_matched(chained):
    assert run(chained, DECISIONS, "--apply") == 0
    commit(chained)
    # White's alias points through White's hop; a Black alias must not.
    edit(chained, "contracts/retired_ids.json", lambda r: r["retired"]["acme_pla_acmeplablack_1000_175_p"].update(
        replaced_by="acme_pla+_white_1000_175_p"))
    assert baseline_errors(chained)


def test_new_entry_cannot_use_a_hop(chained):
    """Only an entry already approved against the old record may follow it."""
    assert run(chained, DECISIONS, "--apply") == 0
    edit(chained, "contracts/retired_ids.json", lambda r: r["retired"][P.format("basicred")].update(
        replaced_by="acme_pla+_white_1000_175_p", reason="rename", ref=URL))
    assert baseline_errors(chained) and verify(chained) == 1


def test_later_rename_re_points_a_cleanup(repo):
    assert run(repo, DECISIONS, "--apply") == 0
    commit(repo)
    write_source(repo, AFTER[:1] + [group("Acme {color_name}", ["White"], "PLA+")] + AFTER[2:])
    old, new = "acme_pla+_white_1000_175_p", "acme_pla+_acmewhite_1000_175_p"
    decisions = {"approved": True, "notes": {}, "pairs": {old: new}, "cleanup": {}, "removed": {}}
    assert run(repo, decisions, "--apply", audit="docs/audits/2026-12-02-cleanup.json") == 0
    assert registry(repo)[P.format("pla+white")]["replaced_by"] == new
    assert baseline_errors(repo) == []
    edit(repo, "contracts/retired_ids.json", lambda r: r["retired"][P.format("pla+white")].update(
        replaced_by=P.format("plainred")))
    assert baseline_errors(repo)


def test_rollback_needs_exact_reinstatement(repo):
    assert run(repo, DECISIONS, "--apply") == 0
    commit(repo)
    edit(repo, "contracts/retired_ids.json", lambda r: r["retired"].pop(P.format("oldblue")))
    assert any("exact reinstatement" in error for error in baseline_errors(repo))
    write_source(repo, AFTER + [BEFORE[3]])
    sync_baseline(repo)
    assert baseline_errors(repo) == []


def test_retired_id_must_not_reappear_even_when_removed(repo):
    assert run(repo, DECISIONS, "--apply") == 0
    commit(repo)
    write_source(repo, AFTER + [BEFORE[3]])
    sync_baseline(repo)
    assert any("must not reappear" in error for error in baseline_errors(repo))


def test_duplicate_source_ids_fail_cleanly(repo, capsys):
    write_source(repo, AFTER + [AFTER[0]])
    assert run(repo) == 1
    assert "duplicate compiled public ID" in capsys.readouterr().err
    assert len(catalog_records(repo, "HEAD")) == 6



# --- Each layer alone: the registry rules ---

def k(template, color, material="PLA"):
    return f"acme.json::Acme::{template}::{template.replace('{color_name}', color)}::{material}::1000::1.75::plastic::False"


def e(target, reason, key, ref=AUDIT):
    return {"replaced_by": target, "reason": reason, "ref": ref, "source": "a" * 40, "retired_key": key}


def review(key, target, new_key):
    return {"cleanup": {"key": key, "replaced_by": target, "new_key": new_key,
                        "changes": cleanup_changes(key, new_key), "note": "n"}}


def rules(retired, current, previous=None, historical=None, audits=None):
    from scripts.lib.retired_ids import check_registry
    historical = historical or {}
    return check_registry({"version": 1, "retired": retired}, {"version": 1, "retired": previous or {}},
                          historical, current, current, audits=audits)[0]


OLD_KEY, NEW_KEY, OTHER_KEY = k("PLA+ {color_name}", "White"), k("{color_name}", "White", "PLA+"), k("{color_name}", "Red")
CLEAN = e("new", "cleanup", OLD_KEY)


def test_cleanup_matches_its_review_exactly():
    current, historical = {NEW_KEY: "new", OTHER_KEY: "other"}, {OLD_KEY: "old"}
    ok = review(OLD_KEY, "new", NEW_KEY)
    assert rules({"old": CLEAN}, current, historical=historical, audits={"old": ok}) == []
    for audits, target, message in [
        ({}, "new", "no reviewed cleanup decision"),
        ({"old": review(OTHER_KEY, "new", NEW_KEY)}, "new", "no reviewed cleanup decision"),
        ({"old": ok}, "other", "not the reviewed record"),
        ({"old": review(OLD_KEY, "new", OTHER_KEY)}, "new", "not the reviewed record"),
    ]:
        errors = rules({"old": {**CLEAN, "replaced_by": target}}, current, historical=historical, audits=audits)
        assert any(message in error for error in errors), (message, errors)


@pytest.mark.parametrize("mid, ok", [
    (e("final", "rename", NEW_KEY, URL), True),
    (e("final", "rename", k("Acme Other {color_name}", "White", "PLA+"), URL), False),  # another record's hop
    (e("elsewhere", "rename", NEW_KEY, URL), False),                                   # leads somewhere else
])
def test_cleanup_follows_only_its_own_later_hop(mid, ok):
    final = k("Acme {color_name}", "White", "PLA+")
    retired = {"old": {**CLEAN, "replaced_by": "final"}, "new": mid}
    errors = rules(retired, {final: "final", OTHER_KEY: "elsewhere"}, previous=copy.deepcopy(retired),
                   audits={"old": review(OLD_KEY, "new", NEW_KEY)})
    assert any("registry old: identity mismatch: replacement is not the reviewed" in error for error in errors) != ok


HOPS = [
    # reason of the older entry, its key, the middle record's key, unrelated middle key
    ("duplicate", k("Acme Silk {color_name}", "White"), k("Silk {color_name}", "White"), k("Matte {color_name}", "White")),
    ("rename", k("PLA Silk {color_name}", "White"), k("Silk {color_name}", "White"), k("Matte {color_name}", "White")),
    ("reclassification", k("Silk {color_name}", "White", "TPU"), k("Silk {color_name}", "White", "TPU-95A"),
     k("Matte {color_name}", "White", "TPU-95A")),
]


@pytest.mark.parametrize("reason, key, mid_key, wrong_key", HOPS)
def test_hop_proves_each_rule_against_the_middle_record(reason, key, mid_key, wrong_key):
    final = k("Renamed {color_name}", "White", "PETG")

    def errors(mid, previous=True, mid_reason="cleanup"):
        retired = {"old": e("final", reason, key, URL), "mid": e("final", mid_reason, mid, AUDIT)}
        found = rules(retired, {final: "final"}, previous=copy.deepcopy(retired) if previous else None,
                      historical={} if previous else {key: "old", mid: "mid"},
                      audits={"mid": review(mid, "final", final)})
        return [error for error in found if error.startswith("registry old: identity mismatch")]

    assert errors(mid_key) == []
    assert errors(wrong_key)                                # another product's hop proves nothing
    assert errors(mid_key, previous=False)                  # a new entry never uses a hop
    assert errors(mid_key, mid_reason="rename")             # the hop must prove itself too


def test_entries_cannot_vouch_for_each_other():
    a, b = k("Acme Silk {color_name}", "White"), k("Silk {color_name}", "White")
    final = k("Renamed {color_name}", "White", "PETG")
    retired = {"a": e("final", "duplicate", a, URL), "b": e("final", "duplicate", b, URL)}
    errors = rules(retired, {final: "final"}, previous=copy.deepcopy(retired))
    assert len([error for error in errors if "identity mismatch" in error]) == 2


def test_hops_can_be_chained_to_one_that_proves_itself():
    a, b = k("Acme Silk {color_name}", "White"), k("Silk {color_name}", "White")
    c, final = k("Silky {color_name}", "White"), k("Silky {color_name}", "White", "PETG")
    retired = {"a": e("final", "duplicate", a, URL), "b": e("final", "cleanup", b), "c": e("final", "cleanup", c)}
    audits = {"b": review(b, "c", c), "c": review(c, "final", final)}
    assert rules(retired, {final: "final"}, previous=copy.deepcopy(retired), audits=audits) == []
    broken = {**audits, "c": review(c, "elsewhere", final)}
    errors = " ".join(rules(retired, {final: "final"}, previous=copy.deepcopy(retired), audits=broken))
    assert "registry c: identity mismatch" in errors
    # c no longer reaches the record, so nothing may be proven through it.
    only_c = {"a": retired["a"], "c": {**retired["c"], "retired_key": b}}
    audits = {"c": review(b, "elsewhere", final)}
    errors = " ".join(rules(only_c, {final: "final"}, previous=copy.deepcopy(only_c), audits=audits))
    assert "registry a: identity mismatch" in errors


def test_proof_continues_through_a_hop_that_needs_one_itself():
    a, b = k("Acme Silk {color_name}", "White"), k("Silk {color_name}", "White")
    c, final = k("Silk™ {color_name}", "White"), k("Other {color_name}", "White", "PETG")
    retired = {"a": e("final", "duplicate", a, URL), "b": e("final", "rename", b, URL), "c": e("final", "cleanup", c)}
    assert rules(retired, {final: "final"}, previous=copy.deepcopy(retired), audits={"c": review(c, "final", final)}) == []


def test_cleanup_keeps_an_older_reviewed_binding(repo):
    """A reviewed decomposition of the same ID still proves the retirements that rely on it."""
    from scripts.lib.retired_ids import reviewed_bindings
    assert run(repo, DECISIONS, "--apply") == 0
    pid, older = P.format("pla+white"), {"key": "x", "line": "PLA+", "color": "White"}
    ref = "docs/audits/older.json"
    (repo / ref).write_text(json.dumps({"bindings": {pid: older}}))
    entry = existing(P.format("flexgray"), "Acme Flex {color_name}", "Acme Flex Gray")
    for order in (lambda r: {"alias": {**entry, "ref": ref}, **r}, lambda r: {**r, "alias": {**entry, "ref": ref}}):
        binding = reviewed_bindings({"retired": order(registry(repo))}, repo)[pid]
        assert {f: v for f, v in binding.items() if f != "cleanup"} == older
        assert binding["cleanup"]["note"] == "plus"


def test_alias_follows_an_ordinary_rename_it_cannot_see_through():
    alias, old = k("Acme Silk {color_name}", "White"), k("Silk {color_name}", "White")
    final = k("Silk™ {color_name}", "White")
    retired = {"alias": e("final", "duplicate", alias, URL), "old": e("final", "rename", old, URL)}
    assert rules(retired, {final: "final"}, previous=copy.deepcopy(retired)) == []
    wrong = {**retired, "alias": e("final", "duplicate", k("Acme Matte {color_name}", "White"), URL)}
    assert rules(wrong, {final: "final"}, previous=copy.deepcopy(wrong))


def test_audit_must_be_a_regular_file(repo):
    assert run(repo, DECISIONS, "--apply") == 0
    real = repo / "docs" / "audits" / "real.json"
    (repo / AUDIT).rename(real)
    (repo / AUDIT).symlink_to(real)
    with pytest.raises(ValueError, match="must exist"):
        load_cleanup(AUDIT, repo)


def test_audit_cannot_both_map_and_remove_an_id(repo):
    assert run(repo, DECISIONS, "--apply") == 0
    edit(repo, AUDIT, lambda a: a["removals"].update(
        {P.format("basicred"): {"key": a["mappings"][P.format("basicred")]["key"], "note": "gone"}}))
    with pytest.raises(ValueError, match="both mapped and removed"):
        load_cleanup(AUDIT, repo)


# --- Each layer alone: the scope check ---

def rec(pid, **fields):
    return {"id": pid, "name": "n", "material": "PLA", "density": 1.24, **fields}


def scope(tamper=None):
    """A valid cleanup (one mapping, one removal, one older retirement), then one tampering."""
    s = {"base": {"old": (OLD_KEY, rec("old")), "gone": (OTHER_KEY, rec("gone")), "keep": ("kk", rec("keep"))},
         "before": {"alias": e("old", "duplicate", k("Acme PLA+ {color_name}", "White"), URL)},
         "head": {"new": (NEW_KEY, rec("new", material="PLA+")), "keep": ("kk", rec("keep"))},
         "after": {"alias": e("new", "duplicate", k("Acme PLA+ {color_name}", "White"), URL),
                   "old": dict(CLEAN), "gone": e(None, "removed", OTHER_KEY)},
         "audit": {"mappings": {"old": review(OLD_KEY, "new", NEW_KEY)["cleanup"]},
                   "removals": {"gone": {"key": OTHER_KEY, "note": "n"}},
                   "additions": [], "rekeys": {}, "changes": {}}}
    if tamper:
        tamper(s)
    return reviewed_cleanup.verify_cleanup_scope(s["base"], {"version": 1, "retired": s["before"]}, s["head"],
                                                 {"version": 1, "retired": s["after"]}, s["audit"], AUDIT)


def test_scope_accepts_the_valid_cleanup():
    assert scope() == []


@pytest.mark.parametrize("message, tamper", [
    ("existing retirement removed", lambda s: s["after"].pop("alias")),
    ("existing entry changed replaced_by, source", lambda s: s["after"]["alias"].update(source="c" * 40, replaced_by="new")),
    ("was not retired to it", lambda s: s["after"]["alias"].update(replaced_by="keep")),
    ("re-point it to the final ID", lambda s: s["after"]["alias"].update(replaced_by="old")),
    ("IDs removed without a retirement", lambda s: s["head"].pop("keep")),
    ("retirements for IDs that were not removed", lambda s: s["after"].update(keep=e("new", "duplicate", "kk", URL))),
    ("retired_key is not", lambda s: s["after"]["old"].update(retired_key=OTHER_KEY)),
    ("audit mappings differ", lambda s: s["audit"]["mappings"].clear()),
    ("audit removals differ", lambda s: s["audit"]["removals"].clear()),
    ("uses exactly one audit", lambda s: s["after"]["gone"].update(ref="docs/audits/other.json")),
    ("replacement differs from the audit", lambda s: s["after"]["old"].update(replaced_by="keep")),
    ("audited replacement key does not match", lambda s: s["audit"]["mappings"]["old"].update(new_key=OTHER_KEY)),
    ("audited replacement key does not match", lambda s: s["audit"]["mappings"]["old"].update(replaced_by="nope")),
    ("unlisted additions", lambda s: s["head"].update(extra=("x", rec("extra")))),
    ("unlisted rekeys", lambda s: s["head"].update(keep=("other", rec("keep")))),
    ("unlisted changes", lambda s: s["head"].update(keep=("kk", rec("keep", density=2)))),
    ("unlisted changes", lambda s: s["head"].update(new=(NEW_KEY, rec("new", density=2)))),
])
def test_scope_rejects(message, tamper):
    assert any(message in error for error in scope(tamper)), scope(tamper)


def test_merge_into_an_existing_record_does_not_count_as_its_change():
    def merge(s):
        s["base"]["new"] = (NEW_KEY, rec("new", material="PLA+", density=9))
        s["head"]["new"] = (NEW_KEY, rec("new", material="PLA+", density=9))
    assert scope(merge) == []


def test_ci_rejects_a_second_audit(repo, capsys):
    assert run(repo, DECISIONS, "--apply") == 0
    edit(repo, "contracts/retired_ids.json",
         lambda r: r["retired"][P.format("oldblue")].update(ref="docs/audits/second.json"))
    assert verify(repo) == 1
    assert "exactly one audit, found 2" in capsys.readouterr().err


def test_ci_rejects_an_audit_that_the_base_already_has(repo, capsys):
    assert run(repo, DECISIONS, "--apply") == 0
    text = (repo / AUDIT).read_text()
    git(repo, "stash", "-q", "-u")
    (repo / AUDIT).parent.mkdir(parents=True, exist_ok=True)
    (repo / AUDIT).write_text(text)
    commit(repo)
    (repo / AUDIT).unlink()
    commit_base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "--", AUDIT)
    write_source(repo, AFTER)
    git(repo, "checkout", "-q", "stash@{0}", "--", "contracts")
    assert verify(repo, commit_base) == 1
    assert "already exists" in capsys.readouterr().err


def test_removing_the_entry_does_not_unlock_its_audit(repo, capsys, monkeypatch):
    assert run(repo, DECISIONS, "--apply") == 0
    commit(repo)
    monkeypatch.setattr(rename_migration, "ROOT", repo)
    monkeypatch.setattr(rename_migration, "REGISTRY_PATH", repo / "contracts" / "retired_ids.json")
    write_registry(repo, {})
    edit(repo, AUDIT, lambda a: a["notes"].update(gone="Another story."))
    assert rename_migration.verify_main("HEAD", if_renames=True) == 1
    assert "historical rename audit differs" in capsys.readouterr().err


@pytest.mark.parametrize("old, new, historical, expected", [
    (k("PLA {color_name}", "Black"), k("{color_name}", "Black"), False, "rename"),
    (k("Acme {color_name}", "Black"), k("{color_name}", "Black"), True, "duplicate"),
    (k("{color_name}", "Black", "TPU"), k("{color_name}", "Black", "TPU-95A"), False, "reclassification"),
    (k("Silk {color_name}", "Black"), k("{color_name}", "Black"), False, None),
    (k("Silk {color_name}", "Black"), k("{color_name}", "Black"), True, None),
    (k("{color_name}", "Black"), k("{color_name}", "Black", "PLA+"), False, None),
])
def test_automatic_reason(old, new, historical, expected):
    if expected:
        assert reviewed_cleanup.automatic_reason(old, new, historical) == expected
    else:
        with pytest.raises(ValueError):
            reviewed_cleanup.automatic_reason(old, new, historical)


# --- Reinstatement: a survivor renamed back to the name of its retired twin ---

TWIN = "acme_pla_flexgray_1000_175_p"
TWIN_KEY = "acme.json::Acme::Flex {color_name}::Flex Gray::PLA::1000::1.75::plastic::False"


@pytest.fixture
def twin(repo):
    """main retired "Flex Gray" in favor of "PLA Flex Gray"; the cleanup renames the survivor back."""
    before = BEFORE[:4] + [group("PLA Flex {color_name}", ["Gray"])]
    write_source(repo, before)
    write_registry(repo, {
        TWIN: {**existing(P.format("plaflexgray"), "x", "x"), "retired_key": TWIN_KEY},
        "acme_pla_acmeflexgray_1000_175_p": existing(P.format("plaflexgray"), "Acme Flex {color_name}", "Acme Flex Gray"),
    })
    sync_baseline(repo)
    commit(repo)
    assert baseline_errors(repo) == []
    write_source(repo, AFTER)
    return repo


TWIN_DECISIONS = {**DECISIONS, "pairs": {**DECISIONS["pairs"], P.format("plaflexgray"): TWIN}}


def test_exact_twin_is_reinstated(twin, capsys):
    assert run(twin, TWIN_DECISIONS, "--apply") == 0
    assert "1 reinstated" in capsys.readouterr().out
    after = registry(twin)
    assert TWIN not in after
    assert after[P.format("plaflexgray")]["replaced_by"] == TWIN
    assert after["acme_pla_acmeflexgray_1000_175_p"]["replaced_by"] == TWIN   # other aliases follow
    assert load_cleanup(AUDIT, twin)["additions"] == []
    assert verify(twin) == 0 and baseline_errors(twin) == []
    commit(twin)
    assert baseline_errors(twin) == []


@pytest.mark.parametrize("groups", [
    AFTER[:3] + [group("{color_name}", ["Flex Gray"])],                                        # same ID, other template
    AFTER[:3] + [group("Flex {color_name}", ["Gray"], weights=[{"weight": 1000.0, "spool_type": "plastic"}])],
])
def test_retired_id_under_another_key_is_a_reuse(twin, capsys, groups):
    write_source(twin, groups)
    before = registry(twin)
    assert run(twin, TWIN_DECISIONS, "--apply") == 1
    assert "back under a different identity key" in capsys.readouterr().err
    assert registry(twin) == before


def test_ci_rejects_a_deleted_entry_without_its_exact_record(twin, capsys):
    assert run(twin, TWIN_DECISIONS, "--apply") == 0
    edit(twin, "contracts/retired_ids.json", lambda r: r["retired"].pop("acme_pla_acmeflexgray_1000_175_p"))
    assert verify(twin) == 1
    assert "acme_pla_acmeflexgray_1000_175_p: existing retirement removed" in capsys.readouterr().err
    assert baseline_errors(twin)


def test_scope_check_compares_the_exact_key():
    entry = e("new", "duplicate", "exact", URL)
    assert reviewed_cleanup.reinstated({"a": entry}, {"a": ("exact", {})}) == {"a"}
    assert reviewed_cleanup.reinstated({"a": entry}, {"a": ("exact ", {})}) == set()
    assert reviewed_cleanup.reinstated({"a": entry}, {}) == set()


def test_ci_rejects_keeping_the_entry_of_a_reinstated_id(twin):
    before = registry(twin)
    assert run(twin, TWIN_DECISIONS, "--apply") == 0
    edit(twin, "contracts/retired_ids.json", lambda r: r["retired"].update({TWIN: before[TWIN]}))
    assert baseline_errors(twin) and verify(twin) == 1
