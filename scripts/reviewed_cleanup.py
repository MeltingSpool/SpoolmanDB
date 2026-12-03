"""Verify or generate a reviewed cleanup: renames, merges and removals in one change.

A rename migration proves itself: every pair follows an automatic rule and nothing
else changes. A cleanup also contains decisions no rule can prove, such as a merge,
a corrected material or a discontinued product. Those are written in one audit under
``docs/audits/``, with exact keys and an explanation, and the registry accepts only
what the audit lists.

The scope check compares with the trusted base commit, read from git, and requires
that every removed ID is accounted for exactly once:

* ``rename`` and ``reclassification`` follow their automatic rules, one-to-one;
* ``duplicate`` merges into an existing record with the same physical identity;
* ``cleanup`` and ``removed`` match the audit exactly.

Any other difference has to be listed too: new products in ``additions``, changed keys
of surviving IDs in ``rekeys`` and changed fields in ``changes``. Stale or missing
items fail. Listing them does not make them right; it puts them in front of the reviewer.

    python scripts/reviewed_cleanup.py --base-ref main --decisions decisions.json \\
        --audit docs/audits/2026-12-01-cleanup.json --ref <PR URL> --source <SHA or URL> [--apply]

``decisions.json`` is ``{"approved": true, "notes": {code: text}, "pairs": {old: new},
"cleanup": {old: [new, code]}, "removed": {old: code}}``. The data edits are made
first, in the working tree. The tool never guesses a pair: ``pairs`` must pass a rule.
Without ``--apply`` nothing is written. CI runs the scope check through
``rename_migration.py --verify``.
"""

import argparse
from collections import Counter
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.compile_id_baseline import (  # noqa: E402
    BASELINE_PATH, check_baseline_manifest_detailed, compile_current_id_manifest,
)
from scripts.lib.duplicate_catalog import (  # noqa: E402
    catalog_records, check_reclassification, identity_from_key, rename_identity,
)
from scripts.lib.retired_ids import (  # noqa: E402
    MIGRATION_REASONS, REVIEWED_REASONS, cleanup_changes, load_cleanup, load_contract, valid_audit_path, valid_source,
)

DECISION_FIELDS = {"approved", "notes", "pairs", "cleanup", "removed"}
# Fields an entry may change without being listed. A cleanup declares the matching
# key parts in its mapping.
OWN_FIELDS = {
    "rename": {"id", "name"},
    "reclassification": {"id", "name", "material"},
    "cleanup": {"id", "name", "material", "manufacturer", "spool_type", "is_refill"},
}


def is_cleanup(base_registry, head_registry):
    before = base_registry["retired"]
    return any(entry.get("reason") in REVIEWED_REASONS
               for old_id, entry in head_registry["retired"].items() if old_id not in before)


def sample(ids, limit=5):
    ids = sorted(ids)
    return ", ".join(ids[:limit]) + (f" (+{len(ids) - limit} more)" if len(ids) > limit else "")


def field_changes(base_records, head_records, new_entries):
    """{surviving or replacement ID: changed fields} that no retirement accounts for."""
    changes = {}
    for pid in base_records.keys() & head_records.keys():
        old, new = base_records[pid][1], head_records[pid][1]
        changes.setdefault(pid, set()).update(f for f in old.keys() | new.keys() if old.get(f) != new.get(f))
    for old_id, entry in new_entries.items():
        own = OWN_FIELDS.get(entry["reason"])
        if own is None or old_id not in base_records or entry["replaced_by"] not in head_records:
            continue
        # A merge into a record that was already there changes nothing in that record.
        if entry["replaced_by"] in base_records:
            continue
        old, new = base_records[old_id][1], head_records[entry["replaced_by"]][1]
        changes.setdefault(entry["replaced_by"], set()).update(
            f for f in old.keys() | new.keys() if f not in own and old.get(f) != new.get(f))
    return {pid: sorted(fields) for pid, fields in changes.items() if fields}


def reinstated(before, head_records):
    """Retired IDs whose exact record is back, so their entry may be deleted.

    A cleanup can rename a survivor to the name its retired twin had. Only the
    byte-identical identity key counts; any other record under that ID is a reuse.
    """
    return {old_id for old_id, entry in before.items()
            if old_id in head_records and head_records[old_id][0] == entry["retired_key"]}


def rekeyed(base_records, head_records):
    return {pid: [base_records[pid][0], head_records[pid][0]]
            for pid in base_records.keys() & head_records.keys() if base_records[pid][0] != head_records[pid][0]}


def verify_cleanup_scope(base_records, base_registry, head_records, head_registry, audit, ref):
    """Errors unless every difference between the two catalogs is retired or listed."""
    errors = []
    before, after = base_registry["retired"], head_registry["retired"]
    new = {old_id: entry for old_id, entry in after.items() if old_id not in before}

    for old_id, previous in before.items():
        entry = after.get(old_id)
        if entry is None:
            if old_id not in reinstated(before, head_records):
                errors.append(f"registry {old_id}: existing retirement removed")
            continue
        changed = sorted(f for f in previous.keys() | entry.keys() if previous.get(f) != entry.get(f))
        if not changed:
            continue
        hop = new.get(previous["replaced_by"])
        if changed != ["replaced_by"]:
            errors.append(f"registry {old_id}: existing entry changed {', '.join(changed)}")
        elif hop is None or hop["replaced_by"] != entry["replaced_by"]:
            errors.append(f"registry {old_id}: re-pointed to {entry['replaced_by']}, but its old target "
                          f"{previous['replaced_by']} was not retired to it")
    for old_id, entry in after.items():
        if entry["replaced_by"] in after:
            errors.append(f"registry {old_id}: points at retired ID {entry['replaced_by']}; re-point it to the final ID")

    removed = base_records.keys() - head_records.keys()
    if removed - new.keys():
        errors.append(f"IDs removed without a retirement: {sample(removed - new.keys())}")
    if new.keys() - removed:
        errors.append(f"retirements for IDs that were not removed: {sample(new.keys() - removed)}")
    for old_id in new.keys() & removed:
        if new[old_id]["retired_key"] != base_records[old_id][0]:
            errors.append(f"registry {old_id}: retired_key is not the record's identity key")
    for reason, section in (("cleanup", "mappings"), ("removed", "removals")):
        listed = set(audit[section])
        actual = {old_id for old_id, entry in new.items() if entry["reason"] == reason}
        if listed != actual:
            errors.append(f"audit {section} differ from the new {reason} entries: {sample(listed ^ actual)}")
        for old_id in actual:
            if new[old_id]["ref"] != ref:
                errors.append(f"registry {old_id}: a cleanup uses exactly one audit, {ref}")
    for old_id, item in audit["mappings"].items():
        entry = new.get(old_id)
        if entry and entry["replaced_by"] != item["replaced_by"]:
            errors.append(f"registry {old_id}: replacement differs from the audit")
        record = head_records.get(item["replaced_by"])
        if record is None or record[0] != item["new_key"]:
            errors.append(f"{old_id}: audited replacement key does not match {item['replaced_by']}")

    migrated = Counter(entry["replaced_by"] for entry in new.values() if entry["replaced_by"] is not None)
    for old_id, entry in sorted(new.items()):
        if entry["reason"] in MIGRATION_REASONS and migrated[entry["replaced_by"]] > 1:
            errors.append(f"{old_id}: {entry['reason']} must be one-to-one, but {entry['replaced_by']} replaces "
                          f"{migrated[entry['replaced_by']]} IDs; record the merge as cleanup")

    for section, actual in (
            ("additions", set(head_records.keys() - base_records.keys()) - set(migrated)),
            ("rekeys", rekeyed(base_records, head_records)),
            ("changes", field_changes(base_records, head_records, new))):
        listed = set(audit[section])
        if listed - set(actual):
            errors.append(f"audit {section} lists what did not happen: {sample(listed - set(actual))}")
        if set(actual) - listed:
            errors.append(f"unlisted {section}: {sample(set(actual) - listed)}")
        if section != "additions":
            for pid in sorted(listed & set(actual)):
                if audit[section][pid] != actual[pid]:
                    errors.append(f"audit {section} for {pid} must be {actual[pid]}")
    return errors


def verify_main(root, base_ref, base_registry, head_registry):
    """Scope check for CI, against the trusted base commit."""
    refs = {entry["ref"] for old_id, entry in head_registry["retired"].items()
            if old_id not in base_registry["retired"] and entry["reason"] in REVIEWED_REASONS}
    if len(refs) != 1:
        print(f"ERROR: a cleanup uses exactly one audit, found {len(refs)}", file=sys.stderr)
        return 1
    [ref] = refs
    try:
        audit = load_cleanup(ref, root)
        listing = subprocess.run(["git", "ls-tree", base_ref, "--", ref], cwd=root, capture_output=True,
                                 text=True, check=True).stdout
        if listing.strip():
            raise ValueError(f"{ref} already exists in {base_ref}; a cleanup needs its own new audit")
        base = historical_records(root, base_ref)
        head = catalog_records(root)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print(f"ERROR: cannot check cleanup: {exc}", file=sys.stderr)
        return 1
    errors = verify_cleanup_scope(index(base), base_registry, index(head), head_registry, audit, ref)
    if errors:
        print("ERROR: the cleanup does not account for every change:", file=sys.stderr)
        report(errors)
        return 1
    counts = Counter(entry["reason"] for old_id, entry in head_registry["retired"].items()
                     if old_id not in base_registry["retired"])
    print(f"OK: reviewed cleanup against {base_ref}: " +
          ", ".join(f"{count} {reason}" for reason, count in sorted(counts.items())) +
          f"; {len(audit['additions'])} additions, {len(audit['rekeys'])} rekeys, "
          f"{len(audit['changes'])} records with other changes")
    return 0


def report(problems, limit=200):
    for problem in problems[:limit]:
        print(f"  {problem}", file=sys.stderr)
    if len(problems) > limit:
        print(f"  ... and {len(problems) - limit} more", file=sys.stderr)


def index(rows):
    return {row["record"]["id"]: (row["key"], row["record"]) for row in rows}


def historical_records(root, ref):
    """Use the trusted manifest's IDs when current compiler rules read old source."""
    rows = catalog_records(root, ref)
    baseline = json.loads(
        subprocess.run(
            ["git", "show", f"{ref}:{BASELINE_PATH.relative_to(ROOT).as_posix()}"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout
    )
    ids_by_key = baseline["manifest"]
    keys = {row["key"] for row in rows}
    if keys != set(ids_by_key):
        raise ValueError("historical source identities do not match the trusted baseline")
    for row in rows:
        row["record"] = {**row["record"], "id": ids_by_key[row["key"]]}
    return rows


def automatic_reason(old_key, new_key, historical):
    """The rule that proves this pair, or ValueError."""
    if historical:
        if identity_from_key(old_key) != identity_from_key(new_key):
            raise ValueError("not the same physical identity as the existing record")
        return "duplicate"
    if old_key.split("::")[4] == new_key.split("::")[4]:
        if rename_identity(old_key) != rename_identity(new_key):
            raise ValueError("not a pure rename")
        return "rename"
    check_reclassification(old_key, new_key)
    return "reclassification"


def build(base_records, base_registry, head_records, decisions, ref, source, audit_ref):
    """(registry, audit, problems) for explicit decisions about every removed ID."""
    problems = []
    if not isinstance(decisions, dict) or set(decisions) != DECISION_FIELDS:
        return None, None, [f"decisions require exactly {sorted(DECISION_FIELDS)}"]
    registry = copy.deepcopy(base_registry)
    retired = registry["retired"]
    audit = {"version": 1, "kind": "reviewed-cleanup", "approved": decisions["approved"], "notes": decisions["notes"],
             "mappings": {}, "removals": {}, "additions": [], "rekeys": {}, "changes": {}}
    decided = Counter(list(decisions["pairs"]) + list(decisions["cleanup"]) + list(decisions["removed"]))
    removed = base_records.keys() - head_records.keys()
    problems += [f"{pid}: decided more than once" for pid, count in decided.items() if count > 1]
    if removed - decided.keys():
        problems.append(f"{len(removed - decided.keys())} removed ID(s) without a decision: "
                        f"{sample(removed - decided.keys())}")
    if decided.keys() - removed:
        problems.append(f"decisions for IDs that were not removed: {sample(decided.keys() - removed)}")
    targets = {**decisions["pairs"], **{old: item[0] for old, item in decisions["cleanup"].items()}}
    for old_id, new_id in sorted(targets.items()):
        if old_id not in removed:
            continue
        if old_id in retired:
            problems.append(f"{old_id}: already retired")
            continue
        if new_id not in head_records:
            problems.append(f"{old_id}: replacement {new_id} does not exist")
            continue
        old_key, new_key = base_records[old_id][0], head_records[new_id][0]
        try:
            if old_id in decisions["cleanup"]:
                reason, entry_ref = "cleanup", audit_ref
                audit["mappings"][old_id] = {"key": old_key, "replaced_by": new_id, "new_key": new_key,
                                             "changes": cleanup_changes(old_key, new_key),
                                             "note": decisions["cleanup"][old_id][1]}
            else:
                reason, entry_ref = automatic_reason(old_key, new_key, new_id in base_records), ref
        except ValueError as exc:
            problems.append(f"{old_id} -> {new_id}: {exc}")
            continue
        retired[old_id] = {"replaced_by": new_id, "reason": reason, "ref": entry_ref, "source": source,
                           "retired_key": old_key}
    for old_id, note in sorted(decisions["removed"].items()):
        if old_id in removed:
            audit["removals"][old_id] = {"key": base_records[old_id][0], "note": note}
            retired[old_id] = {"replaced_by": None, "reason": "removed", "ref": audit_ref, "source": source,
                               "retired_key": base_records[old_id][0]}
    before = base_registry["retired"]
    back = reinstated(before, head_records)
    problems += [f"{old_id}: retired ID is back under a different identity key"
                 for old_id in sorted(before.keys() & head_records.keys() - back)]
    for old_id in back:
        del retired[old_id]
    new = {old_id: entry for old_id, entry in retired.items() if old_id not in before}
    for old_id in before.keys() - back:
        hop = new.get(before[old_id]["replaced_by"])
        if hop is not None:
            retired[old_id]["replaced_by"] = hop["replaced_by"]
    audit["additions"] = sorted(head_records.keys() - base_records.keys()
                                - {entry["replaced_by"] for entry in new.values()})
    audit["rekeys"] = dict(sorted(rekeyed(base_records, head_records).items()))
    audit["changes"] = dict(sorted(field_changes(base_records, head_records, new).items()))
    return registry, audit, problems


def validate_staged(root, base_ref, base_payload, base_registry, base_records, registry, audit, audit_ref):
    """Build the result in a scratch copy and run every check; ({path: text}, errors)."""
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for sub in ("filaments", "contracts", "docs/audits"):
            if (root / sub).is_dir():
                shutil.copytree(root / sub, stage / sub)
        text = {}
        manifest, errors = compile_current_id_manifest(stage / "filaments")
        if errors:
            return {}, errors
        for path, payload in ((audit_ref, audit), ("contracts/retired_ids.json", registry),
                              (f"contracts/{BASELINE_PATH.name}",
                               {"version": 1, "count": len(manifest), "manifest": dict(sorted(manifest.items()))})):
            text[path] = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
            (stage / path).parent.mkdir(parents=True, exist_ok=True)
            (stage / path).write_text(text[path], encoding="utf-8")
        try:
            load_cleanup(audit_ref, stage)
        except ValueError as exc:
            return {}, [str(exc)]
        result = check_baseline_manifest_detailed(
            baseline_path=stage / "contracts" / BASELINE_PATH.name, filaments_dir=stage / "filaments",
            base_baseline_path=base_payload, strict_head_sync=True,
            retired_path=stage / "contracts" / "retired_ids.json", base_retired=base_registry)
        # A registry error leaves every retirement unapproved; report the cause, not the cascade.
        errors = list(result.structural_errors or result.all_errors)
        errors += verify_cleanup_scope(base_records, base_registry, index(catalog_records(stage)), registry,
                                       audit, audit_ref)
    return text, errors


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("base-ref", "decisions", "audit", "ref", "source"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if not valid_audit_path(args.audit):
        parser.error("--audit must be a .json file directly under docs/audits/")
    if not valid_source(args.source):
        parser.error("--source must be a 40-character commit SHA or an http(s) URL")
    if args.ref.endswith(".json"):
        parser.error("--ref is the review URL; the audit path goes in --audit")
    if (root / args.audit).exists():
        parser.error(f"--audit file already exists: {args.audit}")
    try:
        decisions = load_contract(Path(args.decisions).resolve(strict=True), root, "decisions", "pairs")
        base_payload = load_contract(args.base_ref, root, BASELINE_PATH.name, "manifest")
        base_registry = load_contract(args.base_ref, root, "retired_ids.json", "retired")
        if load_contract(None, root, "retired_ids.json", "retired") != base_registry:
            raise ValueError("the working-tree registry differs from --base-ref; restore it first")
        base_records = index(historical_records(root, args.base_ref))
        head_records = index(catalog_records(root))
        registry, audit, problems = build(base_records, base_registry, head_records, decisions,
                                          args.ref, args.source, args.audit)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    text = {}
    if not problems:
        text, problems = validate_staged(root, args.base_ref, base_payload, base_registry, base_records,
                                         registry, audit, args.audit)
    if problems:
        print("ERROR: cleanup is not safe; nothing was written:", file=sys.stderr)
        report(problems)
        return 1
    new = Counter(entry["reason"] for old_id, entry in registry["retired"].items()
                  if old_id not in base_registry["retired"])
    kept = {pid: entry for pid, entry in base_registry["retired"].items() if pid in registry["retired"]}
    moved = sum(registry["retired"][pid] != entry for pid, entry in kept.items())
    print(", ".join(f"{count} {reason}" for reason, count in sorted(new.items())) +
          f"; {moved} existing retirement(s) re-pointed, {len(base_registry['retired']) - len(kept)} reinstated; "
          f"{len(audit['additions'])} additions, "
          f"{len(audit['rekeys'])} rekeys, {len(audit['changes'])} records with other changes")
    if not args.apply:
        print("Validated. Dry run only; re-run with --apply to write changes.")
        return 0
    from scripts.rename_migration import write_all
    write_all({root / path: value.encode("utf-8") for path, value in text.items()})
    print("Applied: " + ", ".join(text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
