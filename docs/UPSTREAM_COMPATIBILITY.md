# Upstream Compatibility and Divergence Tracker

This document tracks the compatibility status, technical divergence, and capability matrix between **SpoolmanDB** and upstream repositories.

---

## 1. Upstream Relationships

| Upstream Repository     | Role / Type                            | Status              | Observed State & Relationship                                                                                                                                                         |
| :---------------------- | :------------------------------------- | :------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **`Donkie/Spoolman`**   | Application Server & Contract Provider | **ACTIVE UPSTREAM** | Primary target contract provider. This dataset compiles strictly to Spoolman's `ExternalFilament` contract (`spoolman/externaldb.py`).                                                |
| **`Donkie/SpoolmanDB`** | Static Data Repository                 | **ACTIVE UPSTREAM** | Latest observed main: `c67dcd85dd4ff8de9bbc4f1eaa617aa837e95b1a` (2026-10-29), checked 2026-10-30. Selective reconciliation: 20 Sunlu PETG 2.0 variants accepted; conflicts deferred. |

> [!NOTE]
> **SpoolmanDB** operates as an independent community database for 3D printing filaments. It is compatible with the pinned stable Spoolman contract and monitored against the current master canary. It enforces strict public ID stability, data verification guidelines, and rich technical metadata.

---

## 2. Tested Upstream Pins

Upstream testing configurations and machine-tracked status are stored together in [`contracts/upstream_status.json`](../contracts/upstream_status.json):

- **Spoolman Stable Pin (Required Contract)**: `v0.27.1` (`ff8efd517b76a4b2783f29c89e9b9fbcd8cd167b`), verified 2026-11-07.
    - Local snapshot: [`contracts/spoolman_externaldb.py`](../contracts/spoolman_externaldb.py)
    - Contract Check: **PASSING** (current compiled dataset validated)
    - No field/type/enum drift from the previous v0.25.0 pin; the reviewed AST-only snapshot is unchanged. This verifies the external-data contract, not a live server/UI import. See [release and catalog audit](audits/2026-11-07-release-catalog.md).
- **Spoolman Canary (Advisory)**: Branch `master`
    - Contract Check: **PASSING** (No `ExternalFilament` field or type drift)
- **Historical divergence base**: `5b61e755926568ec3b3235701684595872b70b49` (`2025-11-28`)
    - This remains the historical data base from which this catalog diverged; it is not the current upstream head.
- **SpoolmanDB Latest Observed Main**: `c67dcd85dd4ff8de9bbc4f1eaa617aa837e95b1a` (`2026-10-29`)
    - Includes COO (#283), per-color TD (#497), fixed single-color names (#496), Bambu Silk (#486) and Kingroon PLA (#499). [Reconciliation decisions](audits/2026-10-30-reconciliation.md) preserve the historical base and existing IDs.
    - Previous observation: `77c3ad7f4eecd342be72845063fe5b34dad69cd0` (2026-08-31), retained for audit history only; no longer the latest observed head.
- **Spoolman Application Observed Master**: `0fb375c33d3a781210545760e3bcdedb2fa1b6d0` (reviewed 2026-10-27).
    - Database COO support does not add the field to the application's `ExternalFilament` contract.

---

## 3. Capability & Divergence Matrix

Status Enum Definitions:

- **`supported`**: Native field/enum in Spoolman's `ExternalFilament` contract.
- **`extension`**: Field or feature maintained in community source metadata; emitted or handled safely without breaking Spoolman's contract.
- **`upstream`**: Present in upstream SpoolmanDB but not used by Spoolman itself.
- **`upstream-pending`**: Proposed feature awaiting upstream review or merge.
- **`hold`**: Feature held in community pending further consensus or design review.

| Feature / Capability             | Status      | Upstream Spoolman Behavior                                                           | SpoolmanDB Implementation                                                                                                                  | Upstream References                                                     |
| :------------------------------- | :---------- | :----------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------- | :---------------------------------------------------------------------- |
| **`spool_type` Material Enum**   | `supported` | Native enum in `ExternalFilament` (`plastic`, `cardboard`, `metal`)                  | Normalized to strict enum; legacy null types sanitized.                                                                                    | —                                                                       |
| **Refill & `is_refill` Boolean** | `extension` | Absent from `ExternalFilament`; accepts `plastic`/`cardboard`/`metal` or `null` only | Supported (source `refill` normalized to `null` `spool_type` + explicit `is_refill: true`, preserving `legacy_id_spool_type`).             | `Donkie/SpoolmanDB#26`                                                  |
| **Country of Origin (COO)**      | `upstream`  | Absent from `ExternalFilament`; database support is separate                         | Supported in both databases after #283 merged. Upstream uses an assigned-code enum; Community now uses the same assigned ISO alpha-2 enum. | [Merged #283](https://github.com/Donkie/SpoolmanDB/pull/283)            |
| **SDS & TDS URLs**               | `extension` | Absent from `ExternalFilament` (upstream proposals pending)                          | Supported with strict URI format validation.                                                                                               | `Donkie/SpoolmanDB#282`, `Donkie/Spoolman#395`                          |
| **Product & Article Codes**      | `extension` | Absent from `ExternalFilament`                                                       | Supported in community source files.                                                                                                       | `Donkie/SpoolmanDB#198`, `Donkie/SpoolmanDB#263`, `Donkie/Spoolman#789` |
| **EAN / GTIN Barcodes**          | `extension` | Absent from `ExternalFilament`                                                       | Supported (`eans` + `eans_refill` metadata in source files).                                                                               | `Donkie/SpoolmanDB#198`, `Donkie/SpoolmanDB#263`, `Donkie/Spoolman#789` |
| **Transmission distance (TD)**   | `upstream`  | Absent from `ExternalFilament`                                                       | Per-color positive mm; compiled null when unknown; matches database #497.                                                                  | [Merged #497](https://github.com/Donkie/SpoolmanDB/pull/497)            |
| **Public ID Stability**          | `extension` | Spoolman provides opaque native `id: str` field                                      | Protected by automated CI stability gate & baseline manifest.                                                                              | —                                                                       |

---

## 4. Machine-Readable Tracker & Validation

The machine-readable state of this matrix is stored in [`contracts/upstream_status.json`](../contracts/upstream_status.json).

Automated CI tests ([`tests/test_upstream_compatibility.py`](../tests/test_upstream_compatibility.py)) validate that:

1. `contracts/upstream_status.json` is structurally valid and up to date.
2. The Spoolman stable pin in `contracts/upstream_status.json` remains consistent and valid.
3. All capability status enums match allowed values (`supported`, `extension`, `upstream`, `upstream-pending`, `hold`).
4. Repository references use qualified repository notation (`Repository#PR`).
5. SpoolmanDB SHA matches exact 40-character hex SHA.
6. `last_reviewed` matches ISO 8601 date format (`YYYY-MM-DD`).
7. `test_no_false_native_contract_claims` dynamically parses `ExternalFilament` via `load_spoolman_contract()` to ensure native vs extension field assertions remain accurate.

## 5. Reconciliation and material hold

Reviewed 2026-10-30: stable and canary passed for 51,432 records. Existing metadata and 51,412 historical IDs were retained. [Audit and deferred inventory](audits/2026-10-30-reconciliation.md). Issue [#309](https://github.com/Donkie/SpoolmanDB/issues/309) remains **HOLD**: no mass generic-to-specific material migration. Core schema/compiler fixes are separable from Community UI, provenance and audit tooling.
