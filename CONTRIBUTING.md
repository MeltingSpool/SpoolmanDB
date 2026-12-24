# Contributing

Thanks for helping to keep the filament data accurate and up-to-date!

> [!TIP]
> Depending on your comfort with programming tools you can either follow the rest of this guide and open a pull request, or you can [open an issue](https://github.com/MeltingSpool/SpoolmanDB/issues/new/choose). Both are welcome!

## PR rules

- Either...
    - One manufacturer per PR. Size doesn't matter; a full catalog in one PR is fine.
    - One specific kind of change across multiple manufacturers, such as for a cleanup.
- Don't change the workflows, schema or compile script in a data PR. If the
  schema needs changing, open a separate PR and say why.
- Check the [open PRs](https://github.com/MeltingSpool/SpoolmanDB/pulls) to make sure you're not opening a duplicate.
- [Check your changes](#checking-your-changes) before opening a PR.

## Local setup

You only need two tools:

- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs everything else. It uses a gitignored `.venv` folder - nothing is installed system-wide.
- `make`. It comes with macOS (via the Xcode command line tools) and most Linux distributions. On Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install).

Run `make` on its own to list the available commands.

## Make a data change

1. Edit or add `filaments/<manufacturer_slug>.json`. Prefer one manufacturer or one related correction set per pull request.
2. Add source links and/or evidence to the pull request.
3. Make sure to follow all [data rules](#data-rules).
4. Do not guess missing tare, identifiers, spool type, or temperature. If you can't find the data, skip it. Density is the exception: see below.

### Use the scraper

To use the scraper framework to scrape a manufacturer's website for data, simply run the following:

```bash
# Run a scraper for a manufacturer
uv run python scripts/scraper/run.py <manufacturer>

# Run in dry-run mode (no changes)
uv run python scripts/scraper/run.py <manufacturer> --dry-run

# Show detailed output
uv run python scripts/scraper/run.py <manufacturer> --verbose
```

## Data rules

### Data sources

> [!IMPORTANT]
> We accept **ONLY** these sources:
>
> - Official website or TDS files of the manufacturer
> - Package and spool labels
> - For spool weights only, a photo _you personally take_ and attach to the PR
>
> PRs relying on any other sources will be rejected.

Data must come from manufacturer pages, documents, and package labels. When the publisher does not provide (correct) color data, the color(s) should be carefully sampled from product images. Unknown data such as country of origin and tare must be left blank rather than guessed.

`density` is required, but most manufacturers don't publish it. If they don't, use the material's default density from `materials.json`.

> [!CAUTION]
> **Don't use AI to generate any data** as it will hallucinate values it thinks are plausible.

### Naming

**Don't repeat the material in the name.** It's already its own field.

```jsonc
"material": "PLA", "name": "PLA {color_name}"   // no
"material": "PLA", "name": "{color_name}"       // yes
```

**Don't put the manufacturer in the name.** Also already its own field.

**Product lines go in `name`.** Series names, finishes and variants:

```jsonc
"name": "Matte {color_name}"
"name": "Silk {color_name}"
"name": "{color_name} Metallic"
"name": "Hyper {color_name}"
```

`{color_name}` is required when `colors` contains multiple entries. With exactly
one color entry, a fixed product name such as `"name": "eMarble"` is also allowed.
Keep the color entry and its hex value; its name is only added to the product
name when you use the placeholder.

### The material field

`material` is the plastic, not the branding. It's used to group and filter across
every manufacturer, so it has to mean the same thing everywhere.

| They call it      | You write                                                   |
| ----------------- | ----------------------------------------------------------- |
| PETG-Tough        | `"material": "PETG"`, `"name": "Tough {color_name}"`        |
| PETG HF           | `"material": "PETG"`, `"name": "HF {color_name}"`           |
| TPU for AMS       | `"material": "TPU"`, `"name": "{color_name} for AMS"`       |
| TPU 95A           | `"material": "TPU-95A"`, `"name": "{color_name}"`           |
| PLA-CF High Speed | `"material": "PLA-CF"`, `"name": "High Speed {color_name}"` |
| ABS-FR            | `"material": "ABS+FR"`, `"name": "{color_name}"`            |
| ABS-ESD           | `"material": "ABS+ESD"`, `"name": "{color_name}"`           |

Flame-retardant (`FR`) and anti-static (`ESD`) grades are part of the material.
Check `materials.json` for the existing spelling before writing a new one.

`-CF` and `-GF` mean a real carbon or glass fiber additive: `PETG-CF`, `ASA-GF`,
`PETG-CF10`. `-95A` and `-55D` on TPU are shore hardness.

Some blends really are their own material and keep a compound name, like `PA6-GF`
or `PC+ABS`. If the term describes what the plastic is, it goes in `material`. If
it describes a product line, it goes in `name`. If you're not sure, say so in your
PR and we will help.

### Colors

Use the manufacturer's own color name, translated to English if needed. Don't
invent nicer ones.

`{color_name}` is a placeholder for the `name` field. Never put it in a color's
`name`, that field takes the literal color.

`hex` is a string or array of strings with six hex digits, no leading `#`, optionally two more for alpha on
transparent filaments. Use the manufacturer's code if they publish one, otherwise
take it off a product photo. Don't default to `FF0000` for "Red".

Multi-color filaments set `hex` to a list of two or more swatches instead of a
single swatch, plus a `multi_color_direction` that says how the colors differ:
`coaxial` if they run side by side, `longitudinal` if the color changes along
the spool, or `thermal` if the color changes with temperature.

_(Extension)_ `thermal` covers color-changing filament. Spoolman only accepts
`coaxial` and `longitudinal`, and rejects the whole catalog on a value outside
them, so we publish these with `multi_color_direction: null`.

The value you set still ships in the published catalog as
`multi_color_direction_ext`, which Spoolman doesn't know and ignores. Read that
field, not `multi_color_direction`, if you want the direction we recorded. Their
swatches reach Spoolman in `color_hexes` either way.

### Spool weight and type

> [!IMPORTANT]
> This data **MUST** come from either the official source for the manufacturer, or a photo _you personally took_ of an empty spool.

The `weights` property takes a list of objects, each containing the following properties:

- **weight**, number, required: The _net_ weight of the filament, without the spool or any cardboard insert
- **spool_weight**, number: The weight of the empty spool
- **spool_type**, enum: The material of the spool, one of `plastic`, `cardboard`, `metal` or _(Extension)_ `refill`
    - _(Extension)_ `refill` is for refills sold without a spool. It exists to make contributions easier. Spoolman only accepts `plastic`, `cardboard` and `metal`, so we automatically convert it to `spool_type: null`. Their IDs end in `_r`, and the value you set ships in the published catalog as `spool_type_ext`, which Spoolman doesn't know and ignores.

Every combination of `weights`, `diameters` and `colors` becomes its own database entry, so only group them in one filament if every combination is actually sold. Otherwise, split it into separate filaments.

### Diameters

`diameters` is a list of the target diameters the product is sold in, in millimeters. These are most commonly `1.75` or `2.85`.

_(Extension)_ `tolerance` is the manufacturer's stated diameter tolerance in millimetres: the ± deviation from the nominal diameter, so `0.03` means `1.75 mm ± 0.03 mm`. It's optional — only set it when the manufacturer publishes a value, and only when that value is the same for every diameter in `diameters`. If the tolerance differs by diameter, split the filament into one entry per diameter.

### Temperatures

`extruder_temp` and `bed_temp` are single values: the temperature to start at
that works in most cases. If the manufacturer publishes a range you can also add
`extruder_temp_range` and `bed_temp_range` as two-element arrays.

> [!IMPORTANT]
> If the manufacturer only publishes a range, add the range alone. Don't pick a
> single value out of it.

### Generic filaments

`filaments/generic.json` has no manufacturer to take colors from, so it uses a
fixed palette instead of photos. That makes it the one exception to the
"don't default to `FF0000`" rule above:

- Plain color names use the [CSS named colors](https://www.w3.org/TR/css-color-4/#named-colors),
  matched case-insensitively and ignoring spaces. "Bright X" counts as X.
- Grey is `7F7F7F`, not CSS `808080`, so it isn't mistaken for the `808080` placeholder.
- Clear and transparent colors use the color they're tinted with (`FFFFFF` when
  untinted) and set `translucent: true`.
- Named combinations such as "Black & Red" become a `hex` list built from the same palette.
- Names with no CSS color, or that describe an effect rather than a color, don't belong in `generic.json`.

### SDS and TDS URLs (Extension)

MeltingSpool supports URLs to the safety data sheet and technical data sheet for filaments. These can be set using the `sds_url` and `tds_url` properties respectively.

### Barcodes and SKUs (Extension)

MeltingSpool can store product codes on individual colors. Set the EAN or GTIN barcode via the `eans` property, and the manufacturer's internal SKU using the `sku` property. Both are an array of strings.

## Checking your changes

| Command                 | What it does                                                                                                        |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `make validate-data`    | Formats the files, then compiles and checks the filament data. Enough for data-only changes.                        |
| `make validate-scripts` | Formats the files, then runs the tests for the scripts and the web UI. Needed if you changed any code.              |
| `make validate`         | Runs both. Your change is ready for a PR when this passes.                                                          |
| `make format`           | Formats the files with Prettier and Black. The validate commands already do this, so you rarely need it on its own. |
| `make web`              | Runs the web UI with your local data at `http://localhost:8998/public/`.                                            |

While iterating on a single file you can also validate just that file:

```bash
uv run python scripts/validate.py 1233d.json
```

(`filaments/1233d.json` also works.) In that mode `materials.json` is not checked and the cross-file checks are scoped to the selected file, so run the full `make validate-data` before submitting.

### Ignoring validator warnings

Sometimes a validator warning is a false positive or represents an intentional decision by the manufacturer. You can ignore specific warnings by adding them to `docs/ignored_warnings.json`.

To add a warning to the ignore list:

```bash
python scripts/audit_ignored_warnings.py add \
  --type <warning_type> \
  --message "<exact warning message>" \
  --reason "<your reason>"
```

Where `<warning_type>` is the warning's category, one of: `colors`, `density`, `entries`, `gtin`, `multicolor`, or `name` — as shown at the start of each warning in the validation output.

The warning message must match exactly what appears in the validation output. The reason should explain why this warning is being ignored (reference a GitHub PR if helpful).

To list currently ignored warnings:

```bash
python scripts/audit_ignored_warnings.py list
```

To remove a warning from the ignore list:

```bash
python scripts/audit_ignored_warnings.py remove --hash <warning_hash>
```

The warning hash is shown when listing ignored warnings.

> [!NOTE]
> This is intended for warnings only. Errors (like invalid GTIN checksums or unresolved duplicate candidates) cannot be ignored - they must be fixed.

The validate commands may reformat files you touched. Commit those changes too: CI fails if any file isn't formatted.
