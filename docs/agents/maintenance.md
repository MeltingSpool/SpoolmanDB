# SpoolmanDB Agents Maintenance Guide

_This guide is written by AI for AI agents. It is maintained alongside the scripts and contracts it describes; where the guide and the code disagree, the code is authoritative._

Use this guide for evidence-backed maintenance. The JSON schemas and compiler are authoritative; the Explorer's relationship diagram is conceptual, not a physical database schema.

[Read the upstream SpoolmanDB rules](https://github.com/Donkie/SpoolmanDB/blob/main/CONTRIBUTING.md). Data updates should align with the upstream rules as much as possible. If rules conflict, prefer the upstream rules, unless otherwise stated.

## 1. Adding a Manufacturer or Filament Family

1. Create or edit a JSON profile under `filaments/<manufacturer_slug>.json`.
2. Match existing casing and schema definitions in `filaments.schema.json`.
3. A manufacturer source file has exactly the top-level fields `manufacturer` (string) and `filaments` (array). Do not add top-level `name` or `url`; the source schema rejects unsupported properties.

## 2. Required Fields

Each source filament definition requires:

- `name`: Product-name template, usually containing `{color_name}`.
- `material`: Material code with a matching entry in `materials.json`.
  For new carbon-fiber variants, use a verified base polymer. `PETG-CF` passes without a percentage; `CF`, `Carbon Fiber` and loading alone (e.g. `CF15`) do not. CI compares additions against the trusted base even when the proposed baseline already includes them. Existing IDs and exact registry reinstatements keep their historical treatment. Generic polymers such as `TPU` do not need a Shore rating.
- `density`: Positive number in g/cm³, supported by evidence.
- `weights`: Array of objects containing `weight` in grams and optional packaging metadata.
    - Unlike upstream, the `spool_weight` parameter is NOT required.
- `diameters`: Array of positive numbers in mm.
- `colors`: Array of color objects using either `hex` or `hexes` as required by the schema. Hex strings contain 6 or 8 hexadecimal characters without `#`; use verified named colors for new catalog entries. Explicit `hex: null` is allowed when no fixed swatch can be specified (for example, evidenced random production-transition colors). Record the reason in an audit; do not invent a gray placeholder or palette. Omitting both fields is still an error. Compiled color fields remain null and no color direction is inferred.

The compiler expands the explicitly defined weight × diameter × color combinations into a flat `filaments.json` array. Compiled records use singular `weight` and `diameter`, `color_hex` or `color_hexes`, and an opaque `id`. These are not the source field names. Do not edit or commit generated `filaments.json`.

See [the source schema](../filaments.schema.json), [the compiled schema](../filaments.compiled.schema.json), and [the contributor guide](../CONTRIBUTING.md).

## 3. Evidence Policy

- Use verifiable manufacturer evidence or explicitly user-approved data: exact product pages, TDS/SDS documents, or label evidence.
- Do not infer, guess, or create unverified speculative variants.
- Do not infer colors, weights, diameters, spool material, tare or identifiers from another family.
- Missing optional metadata is preferable to an unsupported value. Numeric fields cannot faithfully represent qualitative statements such as “room temperature”; do not encode that as 0°C.

## 4. Public-ID Immutability Rule

`scripts/compile_filaments.py::generate_id` derives IDs from manufacturer, material, the expanded source name, weight, diameter and the packaging suffix. Color HEX values are **not** part of the ID. The compiler applies its own normalization; do not construct replacement IDs by hand.

Historical public IDs and their enrolled identity keys in `contracts/compiled_id_baseline.json` must not change, disappear or be rekeyed during ordinary maintenance. New identities are allowed only for verified additions. Metadata corrections must preserve identity. Do not use a breaking-baseline override to deliver ordinary maintenance.

There are four removal exceptions, all recorded in `contracts/retired_ids.json` and checked against a trusted starting commit: an exact, owner-approved true-duplicate migration backed by a reviewed brand audit (`reason: "duplicate"`), an owner-approved naming migration (`reason: "rename"`, see below), an owner-approved material reclassification (`reason: "reclassification"`, see below), and an owner-approved reviewed cleanup (`reason: "cleanup"` or `"removed"`, see below). This is an **intentional breaking migration**: retired entries disappear from the published catalog. Existing Spoolman spools retain their local imported data; Spoolman does not consume the registry or redirect stored external IDs. Publish no separate compatibility catalog. The tooling commit starts with an empty registry and retires nothing.

Each registry entry stores `replaced_by`, `reason` (`"duplicate"`, `"rename"`, `"reclassification"`, `"cleanup"` or `"removed"`), `ref`, `source` (evidence URL or commit SHA), and `retired_key` (the byte-identical original baseline key). `replaced_by` is `null` for a removed ID, and for an older entry whose replacement was later removed, so anything reading the published registry must handle entries without a replacement. For `duplicate`, the replacement must already exist and match physical identity, including normalized ordered line and color tokens. No chains, cycles, invented historical IDs or Black-to-White mappings are allowed. Later target retirement must re-point existing entries to the final survivor without altering their original key/evidence.

Rollback permits **exact reinstatement only**: deleting a registry entry must restore its original ID under its byte-identical `retired_key` and re-enroll that mapping in the same commit. A different key, missing re-enrollment or registry deletion without reinstatement fails validation. Use normal commits/reverts, never history rewriting.

Record the starting main SHA before editing. Compare the final manifest against that immutable starting SHA, not only against a baseline file edited in the same change. Replace `STARTING_MAIN_SHA` in the validation command below with the recorded commit. Require zero historical changed, removed or rekeyed identities, and inspect every new ID and baseline addition.

For an approved duplicate migration, report the exact registered retirements separately; require zero **unregistered** removals, zero changed/rekeyed survivor or unique identities and zero new IDs. `--update --base-ref STARTING_MAIN_SHA` enrolls only the reviewed removals without a breaking override. Strict checking must still match the HEAD baseline exactly.

### Rename migrations

A `rename` entry retires an ID whose group template was renamed to follow the upstream SpoolmanDB naming convention: `name` does not repeat the `material` or `manufacturer` (for PETG, `"PETG - {color_name}"` becomes `"{color_name}"`). The replacement is the **new** ID of the same physical record. It must not be an existing historical ID; merging into an existing record is a `duplicate`. `scripts/lib/retired_ids.py` requires the same source file, manufacturer, material, weight, diameter, spool type, refill status and color. The product line may differ only by text repeating the manufacturer or the material: material tokens, `Carbon Fiber`/`Glass Fiber` for a CF/GF material, and symbols such as `™`. Text before and after the color is compared separately. Dropping any other word (`HF`, `2.0`, `Basic`), reordering words or changing material fails closed. Material reclassification (`TPU` → `TPU-95A`) is not a rename; see [Material reclassifications](#material-reclassifications).

Run one manufacturer per change from a clean starting commit. `scripts/rename_migration.py` performs the rename, the retirements and the baseline enrollment together:

```bash
# Dry run: renames from an upstream change of the same file, or explicit --rename OLD NEW MATERIAL
python scripts/rename_migration.py --file addnorth.json --upstream UPSTREAM_SHA~1 UPSTREAM_SHA \
    --ref https://github.com/Donkie/SpoolmanDB/pull/521 --source UPSTREAM_SHA --base-ref STARTING_MAIN_SHA
# After review, write the source file, registry entries and baseline
python scripts/rename_migration.py ... --apply
```

For an owner-approved manufacturer spelling correction that also changes the source filename, pass `--previous-file`, `--manufacturer-rename OLD NEW` and a new `--audit docs/audits/...json` path. The correction mode requires explicit `--rename` pairs; it records each exact old/new identity key in the audit and only permits the audited filename, manufacturer and product-name changes. Material, color, weight, diameter, spool type, refill status and all other compiled metadata must still match. The upstream review URL goes in `--ref`, and the reviewed upstream commit SHA or URL goes in `--source`.

In standard mode it edits only the matching `name` strings, so formatting is preserved; correction mode also changes the explicitly named top-level manufacturer and source filename. With `--upstream`, upstream renames of groups that this file does not have are reported as `SKIP` and left out; an explicit `--rename` of a missing group is an error. It refuses when a renamed ID already exists, when any old ID lacks exactly one new counterpart, or when the catalog stops compiling. An existing retirement that points at a renamed ID (A → B, then B → C) is re-pointed to the final ID (A → C) with its original `reason`, `ref`, `source` and `retired_key`, so no chain forms.

To leave a color out of a group rename, pass `--keep TEMPLATE COLOR` (repeatable). Use it when upstream also changed that color's name, so renaming it now would publish an intermediate ID that would have to be retired again (for example `--keep "Rock PLA {color_name}" "Rock White"`). A group whose colors are all kept is not renamed. Otherwise the kept colors move into a copy of the group under the old template, placed directly after it, so their compiled records and identity keys are unchanged. Splitting a group rewrites the file, which the helper only does when the file is already in the standard 2-space format. A `--keep` that matches no color of a renamed group is an error.

The helper refuses to run with uncommitted or untracked changes under `filaments/`, `contracts/` or `docs/audits/`. The dry run already builds the complete source, registry and baseline result in a scratch copy and validates it: the trusted baseline and registry checks, plus the rename-only scope check below. Both compare against `--base-ref` as read from git, not against the working tree, so any other change since that commit fails, whether committed or not. `--apply` writes only after the same validation passes, and restores every original file if a write fails. A failed run writes nothing.

The baseline check alone does not prove that a change is rename-only: it accepts unrelated additions and rekeys of unchanged IDs. The scope check does. It requires:

- only new `rename` or `reclassification` retirements, plus existing entries re-pointed onto the final ID of a newly renamed target, with no other registry change;
- exactly the retired old IDs removed and exactly their one-to-one replacements added;
- no key or field change on any other record;
- no compiled field change between a renamed record and its replacement other than `id` and `name`, plus `material` for a reclassification (which must change it).

Run it on a finished rename change or PR with:

```bash
python scripts/rename_migration.py --verify --base-ref STARTING_MAIN_SHA
```

CI runs the same check, with `--if-renames`, on every change that adds a `rename` or `reclassification` retirement. Changes without one skip it.

Report every old → new mapping in the change, and keep ordinary data additions in separate changes.

Two things are never part of a rename migration:

- **`display_name` overrides:** the helper never edits `display_name`, and it refuses to rename a group whose colors have one. Overrides stay as they are; changing such a group needs its own review.
- **Baseline key changes:** a rename migration may not change the identity key of any record that keeps its public ID, and the scope check rejects it. Any baseline key change (rekey) still needs separate approval through its own change.

### Material reclassifications

A `reclassification` entry retires an ID whose group moved from a generic material code to a more specific one for the same physical product (agreed in Icezaza2543/SpoolmanDB-Community#86). Generic codes such as `TPU` stay valid (a filler alone, such as `CF` or `GF`, does not); a record moves only when product-specific evidence confirms the detail the new code adds:

- a hardness (`TPU` → `TPU-85A`) needs a confirmed Shore hardness for that product;
- a base polymer (`CF` → `PETG-CF`, `PC` → `PC+ABS`) needs a confirmed base polymer. A fiber percentage is not required.

The new code must keep every alphanumeric part of the old one and add at least one (`scripts/lib/duplicate_catalog.py::refines_material`): `TPU` → `TPU-85A`, `CF` → `PA-CF` and `PC` → `PC+ABS` qualify; `PLA` → `PLA+`, `PA` → `PETG` and `TPU-85A` → `TPU-95A` do not. The replacement is a new ID with the same source file, manufacturer, weight, diameter, spool type, refill status and color. Its name may also drop the text the new code now carries (`"85A {color_name}"` as `TPU` becomes `"{color_name}"` as `TPU-85A`), including a polymer and Shore hardness written as one word (`"TPU90 {color_name}"` as `TPU` becomes `"{color_name}"` as `TPU-90A`; the `A` may be left out, a `D` may not); any other line difference fails closed. The new code must be listed in `materials.json`.

For compact names, use the polymer in the confirmed code: `Flexible (TPE 88A)` can account for `TPE88`, not `Flexible88`. `TPU95-HF` may shorten to `HF` under `TPU-95A`. The shortcut does not apply when the template contains another number, a slash or a separate scale label: keep names such as `TPU95.5A`, `TPU95 / TPU-98A` and `TPU95 (Shore D)` intact. If you cannot confirm what a name means, keep the original name. If you cannot confirm the polymer or hardness, keep the original material too. A flexible filament does not have to be TPU or have a published Shore rating.

The same helper applies them, one group at a time, with explicit arguments. It never takes a material change from `--upstream` automatically, because upstream's change is not product evidence:

```bash
python scripts/rename_migration.py --file AzureFilm.json \
    --reclassify "85A {color_name}" "{color_name}" TPU TPU-85A \
    --ref AUDIT_OR_ISSUE --source EVIDENCE_URL_OR_SHA --base-ref STARTING_MAIN_SHA
```

Leave colours whose detail is not confirmed on their current material and ID with `--keep TEMPLATE COLOR`. To send groups that share a template and material to different codes, run the helper once per code and `--keep` the other colours. Renames and reclassifications can be combined in one run; each retirement records its own reason. An existing retirement that points at a reclassified ID is re-pointed like one that points at a renamed ID. Its rule (for example, same physical identity) was proven against the intermediate record. That record's key stays in the registry, so the check proves the rule against it again and then requires the intermediate entry to reach the current record by its own proof. Proofs never loop: two entries cannot vouch for each other. Only an entry already on the trusted base may use this; a new entry must satisfy its own rule directly.

### Reviewed cleanups

Some changes are right but cannot be proven by a rule: merging two names of one product, correcting a material (`PLA` → `PLA+`), moving a product to another file, or removing one that never existed. A reviewed cleanup records these together with ordinary renames in one change. Use it only when the other migrations do not fit, and keep the evidence policy: the audit explains each decision, and a missing source is a reason to leave the record alone.

- `cleanup` maps an exact old key to an exact new key. The replacement may be new or existing, and several IDs may share one. The audit must declare every key part that changes (`file`, `manufacturer`, `material`, `color`, `spool_type`, `is_refill`). A color that cannot be read from the key counts as changed. Weight and diameter can never change: that is another product.
- `removed` retires an ID without a replacement.

Make the data edits first, then list a decision for every removed ID in a JSON file outside the repository directories:

```json
{
    "approved": true,
    "notes": { "plus": "The manufacturer lists it as PLA+: https://..." },
    "pairs": { "OLD_ID": "NEW_ID" },
    "cleanup": { "OLD_ID": ["NEW_ID", "plus"] },
    "removed": { "OLD_ID": "NOTE_CODE" }
}
```

```bash
python scripts/reviewed_cleanup.py --base-ref STARTING_MAIN_SHA --decisions decisions.json \
    --audit docs/audits/DATE-NAME.json --ref PR_URL --source SHA_OR_URL
# After review, write the audit, registry and baseline
python scripts/reviewed_cleanup.py ... --apply
```

`pairs` must pass an automatic rule: a rename, a reclassification, or a duplicate of an existing record. The tool never chooses a pair. A rule proves that a pair is _consistent_, not that it is the _right_ product, so check pairs against the source diff. Existing retirements are re-pointed, and become `null` when their target is removed.

A cleanup may rename a record back to the name of a twin that was retired in its favor. The retired ID then returns: the tool deletes its registry entry, but only when the record's identity key is byte-identical to the `retired_key`, including details such as `750.0` against `750` or which words are in the template. Anything else is a reuse of a retired ID and fails.

The generated audit also lists every other difference from the base: new products (`additions`), changed keys of surviving IDs (`rekeys`) and changed fields (`changes`). Review those lists; listing a change does not make it right. CI compares the change with the trusted base through `rename_migration.py --verify` and fails on anything missing or stale. One change uses exactly one new audit, and a merged audit can never be edited.

### Naming and production-lot evidence

- Keep distinct product versions/lines (`PETG 2.0`, `PETG Basic`, `Sunlu PETG v2`). Do not merge Kingroon PETG with PETG Basic without exact SKU/label evidence and owner approval.
- New families use the manufacturer's product name without a redundant manufacturer prefix or material. A color-level display rename uses `display_name` and preserves its ID. A group-template rename changes IDs and requires an approved rename migration (see above).
- For the same family/SKU and packaging, evidence from the newest production lot wins, including buyer-submitted manufacturer labels. Record the lot/revision and source proving recency. Never average or use Git recency. Report “manufacturer revised recommended values in newer lot”, not a presumed formula change.
- If neither duplicate has evidence, retain survivor metadata and record both values/conflicts. That alone does not block an owner-confirmed identity merge.

### Reviewed duplicate tooling

Current official TDS/product pages are valid evidence for the exact product line's printing density/nozzle/bed. Lot/package binding remains required for packaging, spool material and tare. A product-line table does not establish every historical package's availability.

The auditor is read-only on catalog sources. Matching normalized names are candidates, not merge evidence. Ordered normalization retains `+`, versions, qualifiers and repeated tokens; `gray`/`grey` equivalence is comparison-only. `contracts/not_duplicates.json` exempts only exact, human-reviewed ID memberships with evidence, never whole brands or patterns.

The duplicate guard enforces **every current candidate**, existing or new. Only exact memberships in `contracts/not_duplicates.json` may be exempt. New members require review and do not inherit an exemption.

`python scripts/audit_duplicates.py --all` enumerates every source file and reports confirmed non-duplicates and unresolved candidates separately. It exits nonzero for unresolved candidates outside the exact not-duplicate list.

After separate authorization for a brand, create an audit outside `filaments/` and `contracts/` using an already fetched read-only upstream commit:

```bash
python scripts/audit_duplicates.py --brand BRAND --upstream-ref UPSTREAM_SHA --output .git/duplicate-audit
python scripts/merge_duplicates.py --brand BRAND --review docs/audits/BRAND-review.json
# Only after owner approval of exact mappings:
python scripts/merge_duplicates.py --brand BRAND --review docs/audits/BRAND-review.json --apply
```

The review JSON contains `version: 1`, `approved: true`, the audit's `audit_digest`, a pinned full `upstream_ref` SHA, `groups`, `bindings` and `metadata`. Each exact group ID maps to `{approved: true, survivor: ID, retire: [IDs], ref: REVIEW_REFERENCE, source: SHA_OR_URL}`. The selected survivor follows upstream preference, then no manufacturer prefix, evidenced official name, family size; ties require owner selection. Optional `official_names`/`upstream_exceptions` provide manufacturer evidence. `--exclude GROUP_ID` is repeatable. Without a review file the merge command only shows unreviewed proposals; without `--apply` it writes no data.

Ambiguous source decomposition requires a lossless binding `{key: EXACT_KEY, line: PRODUCT_LINE, color: PHYSICAL_COLOR}` keyed by public ID. When a `display_name` hides the source name, also retain `source_color` with its exact original source value; template qualifiers such as `Basic` cannot be discarded or relabeled as a color. Keep those bindings in a repository JSON audit referenced by each affected registry entry's `ref`; the audit file must exist and remain available for later checks. The checker reads the stored key plus that reviewed decomposition, never historical source recovery. Without an explicit base, baseline checks use the committed HEAD registry as their prior state, never the edited registry as its own authorization.

Reviewed manufacturer spelling corrections are exact hops. A later ordinary rename or duplicate re-point must preserve the original correction audit and retired key; it must not rewrite a `B -> C` correction audit into `B -> D`. Duplicate aliases may use only a verified correction transition for the exact retirement chain. The spelling rule may change only the audited manufacturer/file pair and product-line template, never a color label or an unrelated line such as `Basic` to `HF`.

Metadata decisions are explicit objects `{id: SURVIVOR, values: {...}, source: SHA_OR_URL, lot: LOT_OR_REVISION, same_variant: true, approved: true}`. The reviewer establishes newest-lot recency and matching SKU/package; tooling does not infer it from arbitrary lot strings. Only supported ID-neutral fields are accepted. The plan retains the audit's older values/conflicts and supplied evidence. Apply splits exact source cells, preserves untouched compiled metadata/identities, rejects stale reviews, and restores original files after an ordinary write failure. It cannot promise a multi-file transaction across power loss; do not run it concurrently with catalog edits.

CI checks the full current catalog and rejects every unresolved duplicate candidate, existing or new, including surviving subsets after a retirement. Only exact reviewed memberships in `not_duplicates.json` permit exemptions. Candidate detection uses the documented normalized-name and physical-identity matching rules and requests review, not automatic consolidation.

Baseline and retirement checks use a trusted event base: `github.event.before` for pushes and the base SHA for PRs, resolved in CI by `scripts/ci_base_ref.py`. Only an all-zero push base permits explicit HEAD-only checks; an unavailable nonzero base fails closed. The duplicate guard still checks the full catalog, rather than grandfathering existing candidates as warnings.

## 5. Spool/Refill & Package-Matrix Rules

Packaging belongs inside each source `weights` object:

- New physical spool types: `plastic`, `cardboard`, `metal`, or omitted/null when unknown.
- New spoolless products: `spool_type: "refill"`.
- Omit `spool_type` when packaging is unknown. Published `spool_type` includes the source packaging value, including `refill`.
- Public ID suffixes are generated from current spool/refill metadata. Corrections can change IDs; record approved replacements in the retirement registry and baseline rather than preserving obsolete suffixes.
- `spool_weight` is tare, not shipping weight or filament net mass. Preserve unknown values rather than guessing.
- Split definitions whenever available combinations differ. Every generated combination must correspond to an evidenced physical variant.

## 6. SKU / EAN Binding Rule

`sku` and `eans` are arrays on individual source color objects. The compiler carries those arrays to every weight/diameter combination generated for that color; array positions do **not** bind identifiers to different package variants.

Only add exact manufacturer or explicitly approved identifiers. `eans` must be 8, 12, 13 or 14 digits with a valid GTIN Mod-10 checksum: a checksum failure means a transcription error, and the same GTIN in two places is a review warning. Separate definitions when package-specific bindings differ, or retain the gap in the backlog if the current model cannot express it safely. Identifier enrichment must not alter public IDs.

## 7. Validation Commands

For verified new identities only, run enrollment and inspect the baseline diff. Skip this step for metadata, frontend or documentation-only changes:

```bash
python scripts/compile_id_baseline.py --update
git diff -- contracts/compiled_id_baseline.json
```

The diff must contain only the intended additions and the corresponding count change; never rewrite historical entries. Then run the full local validation suite prior to commit:

```bash
python scripts/readme_snapshot.py --write
python scripts/readme_snapshot.py --check
python scripts/format_filaments.py
python scripts/compile_filaments.py
python scripts/audit_duplicates.py --all
python scripts/validate.py --strict
python -m pytest
node tests/test_display_name.mjs
node tests/test_explorer_security.mjs
node tests/test_schema_viewer.mjs
python scripts/check_spoolman_compat.py --mode stable
python scripts/check_spoolman_compat.py --mode canary
python scripts/project_spoolman.py
python scripts/compile_id_baseline.py --strict --base-ref STARTING_MAIN_SHA
git diff --check
git status --short
```

`validate.py` runs one pass over the JSON schemas, the lint rules ported from upstream's `lint_filaments.py`, the semantic checks in `scripts/lib/data_semantics.py`, the Public ID baseline comparison and the duplicate-candidate guard; the `compile_id_baseline` and `audit_duplicates` steps repeat the baseline and duplicate checks standalone so each can be reviewed on its own. Lint and semantic findings split into two classes:

- **Errors** (fail the run): a multi-color `name` missing `{color_name}`; a `name` that is just the material or just the manufacturer; `{color_name}` inside a color name; duplicated or untrimmed names; `hexes` set without `multi_color_direction` or vice versa; `extruder_temp` outside 150–450 °C or `bed_temp` outside 0–160 °C; a value outside its own `*_temp_range`, or a reversed range; a filler-only `material` (`CF`, `CF15`, `Carbon Fiber`) or one missing from `materials.json`; the same manufacturer in two source files; an invalid `country_of_origin`; a GTIN with a bad length or Mod-10 checksum.
- **Warnings** (reported, do not fail): a `name` repeating the material or manufacturer; a density outside the usual band for its base polymer; a pure CSS hex value; a group expanding to more than 60 records; the same GTIN in two places.

Hosted CI runs most of these gates against the trusted event base (formatting as `--check`, no `audit_duplicates.py --all` or `project_spoolman.py`) and additionally runs `rename_migration.py --verify --if-renames`. Two read-only advisors are not gates: `scripts/audit_physical_metadata.py` flags suspicious temperature, density, package and identifier values, and `scripts/reconcile_upstream.py --upstream-ref SHA --community-ref SHA --output DIR` lists field-level drift against an already fetched upstream commit. Run either when adding or correcting a manufacturer; their candidates never authorize edits by themselves.

Stable is required; canary is advisory in hosted CI, so inspect its actual drift/failure output rather than assuming a green overall run means no drift. Frontend changes also require live-browser checks of affected routes and a check that deployed assets/data match the delivered commit.

## 8. Delivery Procedure

External contributors should follow [CONTRIBUTING.md](../CONTRIBUTING.md) and open a focused PR. The owner's explicitly authorized no-PR maintenance workflow is separate:

1. Start from clean, current main and record its SHA; create a local-only scratch branch.
2. Audit first, make only accepted changes, and pass all applicable gates.
3. Create one focused final commit, fast-forward local main, and push main once. Do not push a remote feature branch or open a fallback PR.
4. If branch protection blocks the push, stop without bypassing it or force-pushing.
5. Wait for Build, compatibility, security and deployment checks. Verify published data and any affected UI.
6. If the delivered change breaks CI, inspect the failure and use a normal revert commit when necessary; never rewrite main history.
7. Delete only the delivered local scratch branch after successful verification, and confirm clean main matches origin/main.

## 9. Backlog Reopening Conditions

Keep unresolved evidence, identity and schema items in [the coverage backlog](coverage-backlog.md). Reopen an item when new official/user-approved evidence or explicit schema authorization addresses its blocker. Maintenance Mode does not mean that every current product worldwide has been audited or represented.

## Maintainer CI bypass

For an intentionally approved baseline-history exception, add the `baseline-history-bypass` label to the pull request. Adding or removing the label reruns CI. The label skips comparisons against the trusted base only; strict synchronization between the PR's current sources and baseline, plus all other validation, still runs. Maintainers should apply this label only after reviewing the historical ID changes.
