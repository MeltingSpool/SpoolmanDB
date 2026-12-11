# MeltingSpool's SpoolmanDB

[![Build](https://github.com/MeltingSpool/SpoolmanDB/actions/workflows/build.yml/badge.svg)](https://github.com/MeltingSpool/SpoolmanDB/actions/workflows/build.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Contributions welcome](https://img.shields.io/badge/contributions-welcome-2ea44f.svg)](CONTRIBUTING.md)

An independent, community-maintained catalog of 3D-printing filament. Focused on data quality, and compatible with [Spoolman](https://github.com/Donkie/Spoolman).

## Why Us?

There are many databases for Spoolman. Like [Spoolman's own](https://github.com/Donkie/SpoolmanDB/), which was defunct for a long time before being revived; and
[Icezaza2543's](https://github.com/Icezaza2543/SpoolmanDB-Community/), which improved coverage and automation. So why another project?

Our DB focuses on data quality and simplicity - in that order. We initially forked from Icezaza2543's repository and worked meticulously, across [hundreds of PRs](https://github.com/MeltingSpool/SpoolmanDB/pulls?q=is%3Apr+state%3Amerged+created%3A%3C2026-12-12),
to drastically improve data quality. This includes:

- Identifying and removing duplicates
- Verifying _all_ data from official sources as much as possible
- Removing unverifiable, untrustworthy, and obviously wrong data

The resulting database is the cleanest dataset we know of, and we welcome [contributions](CONTRIBUTING.md)!

## Using the Database

### With Spoolman

For Spoolman, simply set the following environment variables for your setup (Docker, K8s, standalone etc.)

```yaml
- EXTERNAL_DB_URL=https://meltingspool.github.io/SpoolmanDB/
- EXTERNAL_DB_NAME=MeltingSpool
```

### Other Programs

You can access filament and material data via the following URLs:

```
https://meltingspool.github.io/SpoolmanDB/filaments.json
https://meltingspool.github.io/SpoolmanDB/materials.json
```

### Web UI

Just want to browse the data? Using the [Explorer](https://meltingspool.github.io/SpoolmanDB/#explorer), you can:

- Search and filter products, colors, materials, SKUs, and EAN/GTIN values.
- Compare weights, diameters, spool types, and identifiers.
- Open variant links or share filtered searches.
- Follow available TDS/SDS links.

![Explorer showing Sunlu PETG 2.0 variants](./explorer.png)

## Contribute

We happily welcome contributions! Depending on your coding knowledge and how involved you wish to get, there are a few ways to do so:

- Open an issue and [report missing or incorrect data](https://github.com/MeltingSpool/SpoolmanDB/issues/new/choose)
- Send a pull request to correct the data. Please read our [contribution guide](CONTRIBUTING.md) first.
