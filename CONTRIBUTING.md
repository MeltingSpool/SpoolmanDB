# Contributing

Thanks for helping to keep the filament data accurate and up-to-date!

Depending on your comfort with programming tools like Python and JSON and how involved in the codebase you wish to get, you can [open an issue for a data report](https://github.com/MeltingSpool/SpoolmanDB/issues/new/choose) or a pull request for a source-file edit.

This contributing guide is a superset of the [upstream SpoolmanDB contributing guidelines](https://github.com/Donkie/SpoolmanDB/blob/main/CONTRIBUTING.md), as we intend to follow as many of the same guidelines as possible. New values that are not in the upstream SpoolmanDB will be labeled with "Extension".

_Claude Code should also read all files in `.claude/memory/`._

## Before you open a PR

- Either...
    - One manufacturer per PR. Size doesn't matter; a full catalog in one PR is fine.
    - One specific kind of change across multiple manufacturers, such as for a cleanup.
- Link your sources and/or provide evidence in the PR description.
- Check the [open PRs](https://github.com/MeltingSpool/SpoolmanDB/pulls) to make sure you're not opening a duplicate.
- Run the validation below.

To update a PR, push to the same branch. Don't open a new one.

### Setting up dev env

For local development, use Python 3.13+ and Node.js 24+. We strongly recommend creating a virtualenv to manage Python dependencies.

Once you've set up and activated your virtualenv, run the following:

```sh
pip install -r requirements.txt
```

## Make a data change

1. Edit or add `filaments/<manufacturer_slug>.json`. Prefer one manufacturer or one related correction set per pull request.
2. Match names, colors, weights, diameters, and temperatures to manufacturer evidence.
3. Add source links and/or evidence to the pull request.
4. Do not guess missing density, color, tare, identifiers, spool type, or temperature. If you don't know some data, skip it.

### Data sources

Data should come from manufacturer pages, documents, package labels, and recorded measurements. When the publisher does not provide (correct) color data, the color(s) should be carefully sampled from product images. Unknown data such as density, country of origin and tare must be left blank rather than guessed. **Don't use AI to generate the data** as it will hallucinate values it thinks are plausible.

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

Spell it the way the manufacturer does, including their capitalisation.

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
| PC-FR             | `"material": "PC+FR"`, `"name": "{color_name}"`             |

`-CF` and `-GF` mean a real carbon or glass fiber additive: `PETG-CF`, `ASA-GF`,
`PETG-CF10`. `-95A` and `-55D` on TPU are shore hardness.

Some blends really are their own material and keep a compound name, like `PA6-GF`
or `PC+ABS`. If the term describes what the plastic is, it goes in `material`. If
it describes a product line, it goes in `name`.

Carbon fiber filled products need the confirmed base polymer, such as `PETG-CF`. Do not submit `CF` or `Carbon Fiber` unless a base polymer is separately confirmed.

### Colors

Use the manufacturer's own color name, translated to English if needed. Don't
invent nicer ones.

`{color_name}` is a placeholder for the `name` field. Never put it in a color's
`name`, that field takes the literal color.

`hex` is a string or array of strings with six hex digits, no leading `#`, optionally two more for alpha on
transparent filaments. Use the manufacturer's code if they publish one, otherwise
take it off a product photo. Don't default to `FF0000` for "Red".

Multi-color filaments set `hex` to a list of two or more swatches instead of a
single swatch, plus `multi_color_direction`: `coaxial` if the colors run side by
side, `multi_color_direction`: `longitudinal` if the color changes along the spool.

#### Generic filaments

`filaments/generic.json` has no manufacturer to take colors from, so it uses a
fixed palette instead of photos (see #233). That makes it the one exception to
the "don't default to `FF0000`" rule above:

- Plain color names use the [CSS named colors](https://www.w3.org/TR/css-color-4/#named-colors),
  matched case-insensitively and ignoring spaces. "Bright X" counts as X.
- Grey is `7F7F7F`, not CSS `808080`, so it isn't mistaken for the `808080` placeholder.
- Clear and transparent colors use the color they're tinted with (`FFFFFF` when
  untinted) and set `translucent: true`.
- Named combinations such as "Black & Red" become a `hex` list built from the same palette.
- Names with no CSS color, or that describe an effect rather than a color, don't belong in `generic.json`.

`transmission_distance` is a measured positive value in millimeters per color. Never estimate it from a HEX value.

### Spool weight and type

The `weights` property takes a list of objects, each containing the following properties:

- **weight**, number, required: The _net_ weight of the filament, without the spool
- **spool_weight**, number: The weight of the empty spool (see below)
- **spool_type**, enum: The material of the spool, one of `plastic`, `cardboard`, `metal` or _(Extension)_ `refill`
    - _(Extension)_ Use `refill` for refills sold without a spool. Spoolman only accepts `plastic`, `cardboard` and `metal`, so the build publishes refills with `spool_type: null` and `is_refill: true`. Their IDs end in `_r`.

#### Weights, diameters and colors multiply

The build generates every combination of `weights` × `diameters` × `colors`. Two
weights, two diameters and ten colors gives you forty database entries.

So only group things in one object if every combination is actually sold. If the
1 kg spool comes in ten colors but the 5 kg only comes in black, that's two
filament objects, not one object with two weights.

Same for spool types. A filament sold on both cardboard and plastic gets a second
entry under `weights`, but only if every color is available on both.

`weight` is the filament's net weight and is required. `spool_weight` is the
weight of the empty spool and is optional: only set it from a manufacturer value
or your own measurement, and leave it out otherwise. Don't use the shipping
weight from a store listing for either.

### Temperatures

`extruder_temp` and `bed_temp` are single values: the temperature to start at
that works in most cases. If the manufacturer publishes a range you can also add
`extruder_temp_range` and `bed_temp_range` as two-element arrays.

_(Extension):_ Upstream suggests leaving the bed temperature out if none is needed, however we recommend keeping bed temp data instead. Heated beds are a standard feature on 3D printers and help a lot with preventing print failures.

### Other extensions

This version also supports the following properties:

- `sds_url`: a link to the safety data sheet
- `tds_url`: a link to the technical data sheet
- `sku`: the product SKU as provided by the manufacturer
- `eans`: EAN or GTIN barcodes for the product

## Keep the diff clean

- **Don't commit `filaments.json`.** It's generated and gitignored. Committing it
  adds a six-figure line count to your diff.
- Don't commit system files like `.DS_Store` or local workspace files like `.venv`.
- Don't change the workflows, schema or compile script in a data PR. If the
  schema needs changing, open a separate PR and say why.
- Use Prettier and Black to format files before committing them.
    - ```sh
      npx prettier --write .
      python -m black --write .
      ```
- Spell the field names exactly. Unknown keys will fail validation.

## Things we don't store

There are certain fields that have been asked to be added, both upstream and here. Here are fields we will not add, and why:

- **Price:** Prices not only differ across countries and retailers, but time as well. It would be too difficult to track the prices for every spool in the database.
- **`silk` and `metallic` finishes:** They look like `glossy`, and nobody
  filtering a list would know which one to pick. Put it in the name and use
  `"finish": "glossy"`.
- **Scraping scripts:** Commit the data they produce, not the script. When they're committed to the repository, the maintenance burden is passed onto the repository owners.

_(Extension)_ Upstream decided not to add diameter tolerance as it is not consistently published; however, we may add that data at a later time.

## Testing

### Validate data

```sh
python scripts/readme_snapshot.py --write
python scripts/compile_filaments.py
python scripts/validate.py
python scripts/audit_duplicates.py --all
python scripts/check_spoolman_compat.py --mode stable
```

Stable compatibility is merge-blocking and uses the offline contract pinned in [`contracts/upstream_status.json`](contracts/upstream_status.json). The canary check is advisory:

```sh
python scripts/check_spoolman_compat.py --mode canary
```

Before opening a pull request, confirm valid JSON and schemas, source evidence, duplicate safety, accurate colors, and minimal unrelated formatting changes.

### Verify scripts

If any of the scripts change, run the unittests with:

```sh
python -m pytest
```

If the website changes, run:

```sh
python tests/browser_explorer.py
```

### Running the explorer locally

```sh
python scripts/compile_filaments.py
python scripts/validate.py
python -m pytest
node tests/test_display_name.mjs
node tests/test_explorer_security.mjs
python scripts/check_spoolman_compat.py --mode stable
python scripts/readme_snapshot.py --check
python -m http.server 8998
```

Open `http://localhost:8998/public/` to preview the Explorer.
