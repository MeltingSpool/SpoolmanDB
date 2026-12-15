"""Ordered candidate comparison; matching names are never merge evidence."""

import re
import copy
import hashlib
import json
from pathlib import Path
import subprocess


def normalize_name(name, manufacturer="", material="", color=False):
    """Keep order, repetitions, plus signs and version/line qualifiers."""

    def tokens(value):
        return tuple(
            "gray" if token == "grey" else token
            for token in re.findall(r"v?\d+(?:\.\d+)+|[^\W_]+|\+|[^\w\s\[\](){}.,:;\-_/]", value.casefold())
        )

    result = tokens(name)
    if color:
        return result
    prefix = tokens(manufacturer)
    if prefix and result[: len(prefix)] == prefix:
        result = result[len(prefix) :]
    mat = tokens(material)
    # A standalone PLA token is removable; PLA+ is not standalone.
    if len(mat) == 1:
        result = tuple(
            token
            for i, token in enumerate(result)
            if not (token == mat[0] and (i + 1 == len(result) or result[i + 1] != "+"))
        )
    return result


def git_output(root, *args):
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def catalog_records(root, ref=None, source_data=None):
    """Expand exact source cells, retaining their locations for a reviewed planner.

    ``source_data`` (filename -> parsed JSON) reuses already-loaded source
    files; it only applies when no ``ref`` is given.
    """
    from scripts.compile_filaments import expand_filament_data

    def make_canonical_identity_key(
        fname,
        manufacturer,
        fil_template_name,
        compiled_name,
        material,
        weight,
        diameter,
        spool_type,
    ):
        return f"{fname}::{manufacturer}::{fil_template_name}::{compiled_name}::{material}::{weight}::{diameter}::{spool_type}"

    root = Path(root)
    if ref:
        ref = git_output(root, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
        files = git_output(root, "ls-tree", "-r", "--name-only", ref, "--", "filaments").splitlines()
        sources = [
            (Path(name).name, json.loads(git_output(root, "show", f"{ref}:{name}")))
            for name in files
            if name.endswith(".json") and Path(name).parent.as_posix() == "filaments"
        ]
    elif source_data is not None:
        sources = list(source_data.items())
    else:
        # Match the existing compiler's JSON loader; schema/review parsing is stricter.
        sources = [
            (path.name, json.loads(path.read_text(encoding="utf-8")))
            for path in sorted((root / "filaments").glob("*.json"))
        ]
    result, seen_ids, seen_keys = [], set(), set()
    for filename, source in sources:
        for fi, definition in enumerate(source["filaments"]):
            for wi, weight in enumerate(definition["weights"]):
                for di, diameter in enumerate(definition["diameters"]):
                    for ci, color in enumerate(definition["colors"]):
                        cell = {
                            **definition,
                            "weights": [weight],
                            "diameters": [diameter],
                            "colors": [color],
                        }
                        rec = next(expand_filament_data(source["manufacturer"], cell))
                        key = make_canonical_identity_key(
                            filename,
                            source["manufacturer"],
                            definition["name"],
                            rec["name"],
                            rec["material"],
                            rec["weight"],
                            rec["diameter"],
                            source_spool_type(rec),
                        )
                        if rec["id"] in seen_ids or key in seen_keys:
                            raise ValueError(f"duplicate compiled public ID/key: {rec['id']}")
                        seen_ids.add(rec["id"])
                        seen_keys.add(key)
                        result.append(
                            {
                                "record": rec,
                                "key": key,
                                "filename": filename,
                                "definition_index": fi,
                                "weight_index": wi,
                                "diameter_index": di,
                                "color_index": ci,
                                "template": definition["name"],
                                "color": color["name"],
                                "line": definition["name"].replace("{color_name}", "").strip(),
                                "cell": copy.deepcopy(cell),
                            }
                        )
    return result


def source_spool_type(rec):
    """Spool type as written in the source files: refills compile to null + is_refill."""
    return "refill" if rec.get("is_refill") else rec["spool_type"]


def group_id(ids):
    return (
        "dup-" + hashlib.sha256(json.dumps(sorted(ids), ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    )


def candidate_groups(records):
    buckets = {}
    for row in records:
        rec = row["record"]
        identity = tuple(rec[field] for field in ("manufacturer", "material", "weight", "diameter")) + (
            source_spool_type(rec),
            normalize_name(rec["name"], rec["manufacturer"], rec["material"]),
        )
        buckets.setdefault(identity, []).append(row)
    return {
        group_id(row["record"]["id"] for row in rows): sorted(rows, key=lambda row: row["record"]["id"])
        for rows in buckets.values()
        if len(rows) > 1
    }


def catalog_digest(root):
    """Byte fingerprint for stale review/plan detection."""
    root = Path(root)
    files = sorted((root / "filaments").glob("*.json")) + [root / "docs" / "ignored_warnings.json"]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() if path.exists() else b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()


def confirmed_nonduplicates(payload):
    if not isinstance(payload, dict) or "duplicates" not in payload:
        raise ValueError("ignored_warnings must have 'duplicates' field")

    ignored_duplicates = payload["duplicates"]
    if not isinstance(ignored_duplicates, list):
        raise ValueError("ignored_warnings 'duplicates' must be an array")
    confirmed = set()
    for entry in ignored_duplicates:
        if not isinstance(entry, dict):
            raise ValueError("ignored_warnings groups must be objects")
        if set(entry.keys()) != {"ids", "reason"}:
            raise ValueError("ignored_warnings: invalid fields in group")
        ids = entry["ids"]
        if (
            not isinstance(ids, list)
            or len(ids) < 2
            or not all(isinstance(identity, str) and identity for identity in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("ignored_warnings: invalid exact membership")
        gid = group_id(ids)
        if not isinstance(entry["reason"], str) or not entry["reason"].strip():
            raise ValueError(f"ignored_warnings {gid}: missing review evidence")
        confirmed.add(gid)

    return confirmed


def load_confirmed_nonduplicates(root):
    """The confirmed non-duplicate group IDs recorded in docs/ignored_warnings.json."""
    path = Path(root) / "docs" / "ignored_warnings.json"
    return confirmed_nonduplicates(json.loads(path.read_text(encoding="utf-8")))
