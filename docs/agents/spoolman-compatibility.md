# Spoolman compatibility

_This guide is written by AI for AI agents. It is maintained alongside the scripts and contracts it describes; where the guide and the code disagree, the code is authoritative._

This repository validates compiled filament data against Spoolman's `ExternalFilament` model without executing upstream Python.

## Single pin configuration

Stable version and commit values live only in the Spoolman entry in [`contracts/upstream_status.json`](../contracts/upstream_status.json). Do not duplicate them in workflows, tests, scripts, or documentation.

| Key                                               | Purpose                                                    |
| ------------------------------------------------- | ---------------------------------------------------------- |
| `upstreams.spoolman.stable.version`               | Human-readable Spoolman release tag                        |
| `upstreams.spoolman.stable.commit`                | Full git SHA of the required compatibility contract        |
| `upstreams.spoolman.canary.ref`                   | Branch/ref for advisory drift detection (default `master`) |
| `upstreams.spoolman.local_snapshot`               | Offline reviewed AST snapshot used by stable CI            |
| `upstreams.spoolman.repository` / `contract_path` | Source of `externaldb.py` on GitHub                        |

## Modes

### Stable

Required, merge-blocking, and offline:

```bash
python scripts/check_spoolman_compat.py --mode stable
```

- Uses `local_snapshot` and never fetches network data.
- Validates every compiled record and schema enum.
- Runs in the required `compile` job.
- Failure blocks merge.

Current pin values: see [`contracts/upstream_status.json`](../contracts/upstream_status.json).

### Canary

Advisory and non-blocking:

```bash
python scripts/check_spoolman_compat.py --mode canary
```

- Fetches the configured canary ref.
- Compares fields, types, requiredness, and enums with the stable pin.
- Reports exact drift, for example:

    ```text
    ~ density: type float -> int
    + is_refill: bool | None (optional) (present on canary only)
    - weight: float (required) (present on stable only)
    ```

- Exits `2` for drift and `1` for execution failures.
- CI never gates data pull requests on canary failures.

```bash
# Field/type report only (no filaments.json required):
python scripts/check_spoolman_compat.py --mode canary --diff-only
```

### Pin integrity

Weekly or explicit:

```bash
python scripts/check_spoolman_compat.py --mode verify-pin
```

- Fetches the configured stable commit.
- Parses source AST-only.
- Compares fields, types, requiredness, and enums with the local snapshot.
- Does not run in normal pull-request stable checks.
- Failure means the snapshot is out of sync with the pin.

## Determinism proof

Stable mode uses only the local snapshot. Tests verify identical resolution, config-derived labels, and no network access.

## Drift detection proof

Canary tests cover synthetic field, type, enum, and requiredness changes.

## Pin integrity proof

Pin tests mock the fetcher to verify matching and mismatching snapshots.

## Updating the pin

1. Edit `upstreams.spoolman.stable.version` and
   `upstreams.spoolman.stable.commit` in `contracts/upstream_status.json`
   only.
2. Refresh `contracts/spoolman_externaldb.py` from that commit's `externaldb.py`
   (reviewed AST-only extract of enums + `ExternalFilament` + `ExternalFilamentsFile`).
3. Run `python scripts/check_spoolman_compat.py --mode stable` (offline).
4. Run `python scripts/check_spoolman_compat.py --mode verify-pin` (network).
5. Treat pin bumps as explicit contract changes, not as part of routine data PRs.
