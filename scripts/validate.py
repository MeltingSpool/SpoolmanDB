"""Validate the SpoolmanDB catalog.

The validator walks the source files one at a time. For each file it runs every
check that applies to that file — JSON schema, source-name, multi-color, color,
numeric and per-filament semantic checks — and reports the findings grouped
under the file before moving on to the next one. Checks that need more than one
file (duplicate GTIN, the duplicate-candidate review
guard) run once the files have been walked.

Output is rendered with colors, symbols and indentation, and a summary with the
total warning/error counts broken down by check type is printed at the end.

Structural constraints that the JSON schema already enforces (required fields,
types, the ``country_of_origin`` enum, …) are not re-checked here; the schema is
the single source of truth for those.
"""

import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import jsonschema
from unidecode import unidecode

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lib.data_semantics import (  # noqa: E402
    check_filament_name,
    check_multicolor_name,
    check_colors,
    check_numbers,
    check_duplicate_gtins,
    check_filament_semantics,
    check_materials_fillers,
)
from scripts.lib.duplicate_guard import check_duplicate_candidates  # noqa: E402
from scripts.lib.ignored_warnings import (  # noqa: E402
    compute_warning_hash,
    get_ignored_warning_ids,
    load_ignored_warnings,
)

FORMAT_CHECKER = jsonschema.FormatChecker()


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

STYLE = {
    "error": "31",  # red
    "warn": "33",  # yellow
    "ok": "32",  # green
    "header": "36",  # cyan
    "bold": "1",
    "dim": "2",
}


def _colors_enabled() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


_COLORS = _colors_enabled()


def paint(text: str, *styles: str) -> str:
    """Wrap ``text`` in ANSI styles; a no-op when color is disabled."""
    if not _COLORS or not styles:
        return text
    codes = ";".join(STYLE[s] for s in styles)
    return f"\033[{codes}m{text}\033[0m"


# ---------------------------------------------------------------------------
# The low-level checks (unchanged behaviour; unit-tested directly)
# ---------------------------------------------------------------------------


@FORMAT_CHECKER.checks("uri")
def _check_uri(val):
    if not isinstance(val, str):
        return True
    try:
        parsed = urlparse(val)
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc and parsed.hostname)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Findings and reporting
# ---------------------------------------------------------------------------


@dataclass
class Finding:
    severity: str  # "error" | "warning"
    category: str  # "schema", "filename", "name", "multicolor", "colors", "density",
    # "temp", "entries", "material", "gtin", "duplicates"
    file: str
    message: str
    location: str = ""  # e.g. "filaments[2]" or a JSON path; "" for file-level
    hint: str | None = None


class Report:
    """Collects findings, filters ignored warnings, and provides counts."""

    def __init__(self, ignored_ids: set | None = None):
        self.ignored_ids = set(ignored_ids or ())
        self.findings: list[Finding] = []
        self.ignored_count = 0

    def add(self, severity: str, category: str, file: str, message: str, location: str = "", hint: str | None = None):
        if severity == "warning" and compute_warning_hash(category, message) in self.ignored_ids:
            self.ignored_count += 1
            return
        self.findings.append(Finding(severity, category, file, message, location, hint))

    def add_many(self, findings: list[Finding]) -> None:
        for f in findings:
            self.add(f.severity, f.category, f.file, f.message, f.location, f.hint)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    def findings_for(self, file: str) -> list[Finding]:
        return [f for f in self.findings if f.file == file]

    def counts_by_type(self) -> tuple[Counter, Counter]:
        return (
            Counter(f.category for f in self.errors),
            Counter(f.category for f in self.warnings),
        )


def _json_path(path) -> str:
    """Render a jsonschema ``absolute_path`` deque as a short JSON pointer."""
    if not path:
        return ""
    out = "$"
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def _render_finding(f: Finding) -> None:
    if f.severity == "error":
        sym = paint("✗", "error")
        cat = paint(f.category, "error")
    else:
        sym = paint("⚠", "warn")
        cat = paint(f.category, "warn")
    seg = [cat]
    if f.location:
        seg.append(paint(f.location, "dim"))
    seg.append(f.message)
    print("    " + sym + "  " + " · ".join(seg))
    if f.hint:
        print(paint(f"        ↳ {f.hint}", "dim"))


def _print_file_section(file: str, findings: list[Finding]) -> None:
    if not findings:
        print(paint("  ✓", "ok") + f" {file}")
        return
    has_error = any(f.severity == "error" for f in findings)
    mark = paint("✗", "error") if has_error else paint("⚠", "warn")
    n_err = sum(1 for f in findings if f.severity == "error")
    n_warn = len(findings) - n_err
    detail = f" ({n_err} error{'s' if n_err != 1 else ''}, {n_warn} warning{'s' if n_warn != 1 else ''})"
    print("  " + mark + " " + paint(file, "header") + paint(detail, "dim"))
    for f in findings:
        _render_finding(f)


def _print_summary(report: Report, ignored_count: int) -> None:
    errors = report.errors
    warnings = report.warnings
    e_counts, w_counts = report.counts_by_type()

    print(paint("─" * 64, "dim"))
    summary = f"Result: {len(errors)} error{'s' if len(errors) != 1 else ''}, {len(warnings)} warning{'s' if len(warnings) != 1 else ''}"
    if ignored_count:
        summary += f" ({ignored_count} warning{'s' if ignored_count != 1 else ''} ignored)"
    if errors:
        print(paint(summary, "error", "bold"))
    elif warnings:
        print(paint(summary, "warn", "bold"))
    else:
        print(paint(summary, "ok", "bold"))

    if e_counts or w_counts:
        print(f"  Category     {paint("Errors", "error")}   {paint("Warnings", "warn")}")
        for cat in sorted(w_counts):
            print(f"  {cat:<12} {paint(f"{e_counts[cat]:<8}", "error")} {paint(w_counts[cat], "warn")}")


def print_findings(
    label: str,
    where: str,
    errors: list[tuple[str, str | None]],
    warnings: list[tuple[str, str | None]],
    ignored_ids: set | None = None,
) -> bool:
    """Print lint findings for one label/location; return True if any error.

    Kept as a small public helper (used by the tests). The main flow routes
    findings through :class:`Report` so they can be grouped by file and counted.
    """
    if ignored_ids is None:
        ignored_ids = set()
    had_error = False
    for message, hint in errors:
        had_error = True
        _render_finding(Finding("error", label, where, message, "", hint))
    for message, hint in warnings:
        if compute_warning_hash(label, message) in ignored_ids:
            continue
        _render_finding(Finding("warning", label, where, message, "", hint))
    return had_error


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _make_validator(schema: dict) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(schema, format_checker=FORMAT_CHECKER)


def _known_materials(materials_data) -> tuple[set, set]:
    valid_materials = {m["material"] for m in materials_data if "material" in m}
    valid_materials_lower = {m["material"].lower() for m in materials_data if "material" in m}
    return valid_materials, valid_materials_lower


# ---------------------------------------------------------------------------
# Per-file processing
# ---------------------------------------------------------------------------


def _file_findings(
    fname: str,
    data: dict,
    file_display: str,
    validator: jsonschema.Draft202012Validator,
    manufacturer: str,
    valid_materials: set,
    valid_materials_lower: set,
) -> list[Finding]:
    """Run every per-file check against one source file and return its findings."""
    findings: list[Finding] = []

    # 1. JSON schema (structure). If the structure is invalid the deeper
    #    field-level checks are unreliable, so stop here.
    schema_errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    if schema_errors:
        for error in schema_errors:
            findings.append(Finding("error", "schema", file_display, error.message, _json_path(error.absolute_path)))
        return findings

    # 2. Filename should match the manufacturer (transliterated stem).
    expected_stem = re.sub(r"[^a-z0-9]", "", unidecode((manufacturer or "").lower()))
    if expected_stem and fname.removesuffix(".json").lower() != expected_stem:
        findings.append(
            Finding(
                "warning",
                "name",
                file_display,
                f"filename does not match manufacturer {manufacturer!r}",
                "filename",
                f"consider {expected_stem}.json",
            )
        )

    # 3. Per-filament checks.
    for index, filament in enumerate(data.get("filaments", [])):
        loc = f"filaments[{index}]"

        for results in [
            check_filament_name(filament["name"], filament["material"], manufacturer, len(filament["colors"])),
            check_multicolor_name(filament),
            check_colors(filament),
            check_numbers(filament),
            check_filament_semantics(manufacturer, filament, valid_materials, valid_materials_lower),
        ]:
            for category, message, hint in results[0]:
                # Errors
                findings.append(Finding("error", category, file_display, message, loc, hint))
            for category, message, hint in results[1]:
                # Warnings
                findings.append(Finding("warning", category, file_display, message, loc, hint))

    return findings


def main():
    materials_schema_path = ROOT / "materials.schema.json"
    materials_data_path = ROOT / "materials.json"
    filaments_schema_path = ROOT / "filaments.schema.json"
    filaments_dir = ROOT / "filaments"

    # Load ignored warnings (a malformed file just means nothing is ignored).
    try:
        ignored_ids = get_ignored_warning_ids(load_ignored_warnings(ROOT))
    except ValueError:
        ignored_ids = set()

    report = Report(ignored_ids)

    print(paint("Validating SpoolmanDB catalog", "bold"))
    print()

    # ---- materials.json -------------------------------------------------
    try:
        materials = load_json(materials_data_path)
    except Exception as e:
        report.add("error", "schema", "materials.json", f"failed to parse JSON: {e}")
        _print_file_section("materials.json", report.findings_for("materials.json"))
        _print_summary(report, report.ignored_count)
        sys.exit(1)

    materials_validator = _make_validator(load_json(materials_schema_path))
    for error in sorted(materials_validator.iter_errors(materials), key=lambda e: list(e.absolute_path)):
        report.add("error", "schema", "materials.json", error.message, _json_path(error.absolute_path))
    for err in check_materials_fillers(materials, materials_data_path):
        report.add("error", "semantics", "materials.json", err)
    _print_file_section("materials.json", report.findings_for("materials.json"))
    print()

    # ---- load filament source files ------------------------------------
    sources: list[tuple[str, dict | None]] = []
    for fpath in sorted(filaments_dir.glob("*.json")):
        try:
            sources.append((fpath.name, load_json(fpath)))
        except Exception as e:
            sources.append((fpath.name, None))
            report.add("error", "schema", f"filaments/{fpath.name}", f"failed to parse JSON: {e}")

    filaments_schema = load_json(filaments_schema_path)
    validator = _make_validator(filaments_schema)
    valid_materials, valid_materials_lower = _known_materials(materials)

    print(paint(f"Filaments ({len(sources)} files)", "bold"))
    for fname, data in sources:
        file_display = f"filaments/{fname}"
        if data is None:
            # Parse errors were already recorded above.
            _print_file_section(file_display, report.findings_for(file_display))
            continue
        manufacturer = data.get("manufacturer", "")
        file_findings = _file_findings(
            fname, data, file_display, validator, manufacturer, valid_materials, valid_materials_lower
        )
        report.add_many(file_findings)
        _print_file_section(file_display, report.findings_for(file_display))
    print()

    # ---- cross-file checks ---------------------------------------------
    loadable = [(n, d) for n, d in sources if d is not None]
    cross_warnings = check_duplicate_gtins(loadable, None)
    dup_errors, dup_warnings = check_duplicate_candidates(ROOT, source_data={n: d for n, d in loadable})

    cross_file = "cross-file checks"
    for warn in cross_warnings:  # duplicate GTIN (hash type "gtin")
        report.add("warning", "gtin", cross_file, warn)
    for err in dup_errors:
        report.add("error", "duplicates", cross_file, err)
    for warn in dup_warnings:
        report.add("warning", "duplicates", cross_file, warn)
    if report.findings_for(cross_file):
        _print_file_section(cross_file, report.findings_for(cross_file))
        print()

    # ---- compiled filaments.json ---------------------------------------
    compiled_data = ROOT / "filaments.json"
    compiled_schema = ROOT / "filaments.compiled.schema.json"
    if compiled_data.exists():
        try:
            compiled = load_json(compiled_data)
        except Exception as e:
            report.add("error", "schema", "filaments.json (compiled)", f"failed to parse JSON: {e}")
            _print_file_section("filaments.json (compiled)", report.findings_for("filaments.json (compiled)"))
        else:
            compiled_validator = _make_validator(load_json(compiled_schema))
            for error in sorted(compiled_validator.iter_errors(compiled), key=lambda e: list(e.absolute_path)):
                report.add(
                    "error",
                    "schema",
                    "filaments.json (compiled)",
                    error.message,
                    _json_path(error.absolute_path),
                )
            _print_file_section("filaments.json (compiled)", report.findings_for("filaments.json (compiled)"))
        print()

    # ---- summary --------------------------------------------------------
    _print_summary(report, report.ignored_count)

    if report.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
