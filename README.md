# MeltingSpool's SpoolmanDB

[![Build](https://github.com/MeltingSpool/SpoolmanDB/actions/workflows/build.yml/badge.svg)](https://github.com/MeltingSpool/SpoolmanDB/actions/workflows/build.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Contributions welcome](https://img.shields.io/badge/contributions-welcome-2ea44f.svg)](CONTRIBUTING.md)

An independent, community-maintained catalog of 3D-printing filament, compatible with [Spoolman](https://github.com/Donkie/Spoolman).

[**Open the Explorer →**](https://meltingspool.github.io/SpoolmanDB/#explorer) · [Contribute data](CONTRIBUTING.md) · [Compatibility](docs/UPSTREAM_COMPATIBILITY.md)

## Using the Database

### Use with Spoolman

To use the database with Spoolman, simply add a couple of lines to your configuration files:

#### Docker Install

Add the following lines to the `environment` variable of the `docker-compose.yml`:

```yaml
- EXTERNAL_DB_URL=https://meltingspool.github.io/SpoolmanDB/
- EXTERNAL_DB_NAME=EXTERNAL_DB_NAME=MeltingSpool-SpoolmanDB
```

Then, run `docker compose up -d` to apply the changes.

#### Standalone Install

Add the following lines to the end of the `.env` file:

```sh
EXTERNAL_DB_URL=https://meltingspool.github.io/SpoolmanDB/
EXTERNAL_DB_NAME=EXTERNAL_DB_NAME=MeltingSpool-SpoolmanDB
```

Then, run `sudo systemctl restart Spoolman`.

### Web-Based Explorer

Not using Spoolman? No problem! Access the complete filament database via the web explorer.

![Explorer showing Sunlu PETG 2.0 variants](docs/assets/explorer/after-desktop.png)

- Search and filter products, colors, materials, codes, and EAN/GTIN values.
- Compare weights, diameters, spool types, and identifiers.
- Open variant links or share filtered searches.
- Follow available TDS/SDS links.
- Review missing metadata and catalog coverage.

_Completeness indicates available fields only. It does not certify a product or printing profile._

### Other Programs

If you'd like to access the data programmatically, you can fetch the compiled filaments list via the following URL:

```
https://meltingspool.github.io/SpoolmanDB/filaments.json
```

A list of materials is also available:

```
https://meltingspool.github.io/SpoolmanDB/materials.json
```

> [!NOTE]
> The published data is not covered under semantic versioning and properties may change at any time. Compatibility with Spoolman is always guaranteed, but we recommend keeping a local copy of these files with regression tests if properties change.

## Current snapshot

<!-- prettier-ignore-start -->
<!-- readme-snapshot:start -->
- **Published records**: 51,524

| Source | Count |
| --- | ---: |
| Manufacturer source files | 489 |
| Material definitions | 196 |
| Source filament objects | 11,039 |
| Color entries | 35,103 |
| Compiled filament variants | 51,339 |
| Source filaments with country of origin | 8,319 |
| Source filaments with TDS/product links | 5,286 |
| Source filaments with SDS links | 1,755 |
| Manufacturer product code/ID entries | 12,880 |
| EAN/GTIN entries | 2,764 |

Counts in this block are generated from the current repository state. Run `python scripts/readme_snapshot.py --write` after source-data changes. The compiled variant count expands source data across color, diameter, weight, and spool combinations.

### Spool metadata snapshot

| Source weight metadata | Entries |
| --- | ---: |
| `spool_type: plastic` | 8,967 |
| `spool_type: cardboard` | 2,659 |
| `spool_type: metal` | 0 |
| `spool_type: refill` (legacy) | 234 |
| `spool_type: unknow` (legacy) | 16 |
| `spool_type: null` | 0 |
| `spool_type` omitted | 340 |
| Effective refill (`is_refill: true` or legacy `spool_type: refill`) | 274 |
<!-- readme-snapshot:end -->
<!-- prettier-ignore-end -->

Counts are generated from repository source data.

## Data Coverage

The data available in this repository is a superet of SpoolmanDB's available data. It includes all the fields that SpoolmanDB exposes and some more; see the [compatibility matrix](docs/UPSTREAM_COMPATIBILITY.md).

## Contribute

We happily welcome contributions! Depending on your coding knowledge and how involved you wish to get, there are a few ways to do so:

- Open an issue and [report missing or incorrect data](https://github.com/MeltingSpool/SpoolmanDB/issues/new/choose)
- Send a pull request to correct the data

Please read [CONTRIBUTING.md] to learn more about the policies and procedures.

## Documentation

| Need                                 | Read                                                     |
| ------------------------------------ | -------------------------------------------------------- |
| Data format and repository layout    | [Data reference](docs/data-reference.md)                 |
| Evidence, IDs, and maintenance rules | [Maintenance](docs/maintenance.md)                       |
| Spoolman fields and compatibility    | [Upstream compatibility](docs/UPSTREAM_COMPATIBILITY.md) |
| Roadmap and future integrations      | [Roadmap](docs/roadmap.md)                               |
| Evidence gaps and deferred work      | [Coverage backlog](docs/coverage-backlog.md)             |
| Approved migration records           | [Migration history](docs/migration-history.md)           |

Published resources: [filaments.json](https://meltingspool.github.io/SpoolmanDB/filaments.json) · [materials.json](https://meltingspool.github.io/SpoolmanDB/materials.json) · [compiled schema](https://meltingspool.github.io/SpoolmanDB/filaments.compiled.schema.json).

## Thanks to upstream

Thank you to [Donkie](https://github.com/Donkie) for creating and maintaining Spoolman and SpoolmanDB, and to everyone who contributes data and reviews. We appreciate the collaboration on [Inslogic #297](https://github.com/Donkie/SpoolmanDB/pull/297), [country-of-origin support #283](https://github.com/Donkie/SpoolmanDB/pull/283), and the discussion of [material classification #309](https://github.com/Donkie/SpoolmanDB/issues/309).

This project supports that work through focused, evidence-backed contributions. It is independently maintained and does not claim official status or endorsement.
