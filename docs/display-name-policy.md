# Filament display name policy

## Problem

Filament source templates and compiled names should remain authoritative and
upstream-compatible. Material is a separate field and should not be inserted
into display names by application or validation logic.

## Decisions

### Keep compiled `name` upstream-compatible

Compiled `filaments.json` follows [Donkie/SpoolmanDB](https://github.com/Donkie/SpoolmanDB):

- `name` = source template + color expansion only
- `material` = separate authoritative field
- `id` generation is unchanged

The compiler must not prefix material into compiled `name`.

### No schema changes

Do not add `display_name` or any other compiled field. Spoolman and other consumers already treat `name` and `material` as separate values.

### Do not mass-edit source templates

Templates such as `"Plus {color_name}"` are valid upstream-style data. Only change a source template when the manufacturer’s official product name actually includes the material.

### Improve UX in Explorer only

Display and search logic composes a user-facing label from `material` and
`name`.

## Implementation

| Layer                          | Responsibility                                  |
| ------------------------------ | ----------------------------------------------- |
| `scripts/compile_filaments.py` | Expand templates only                           |
| `public/display-name.js`       | `getDisplayName()`, `buildFilamentSearchText()` |
| `public/app.js`                | Render display names and search against them    |
| `scripts/validate.py`          | No material-prefix warning                      |

## Examples

### Raw compiled data

```json
{
    "manufacturer": "AzureFilm",
    "name": "Plus BLACK",
    "material": "ABS"
}
```

### Explorer display

```text
ABS Plus BLACK
```

The Material column still shows `ABS`.

### Search behavior

Search matches:

- raw `name` (`Plus BLACK`)
- composed display text (`ABS Plus BLACK`)
- `material` (`ABS`)
- manufacturer, product codes/IDs, EAN/GTINs, and color hex values already indexed by Explorer

Searching `ABS Plus` finds the variant through the material field.

### Names that already include material

```json
{
    "name": "ABS Prime White",
    "material": "ABS"
}
```

Explorer display remains `ABS Prime White`.

### Embedded material substrings

```json
{
    "name": "ePLA Matte BLACK",
    "material": "PLA"
}
```

`ePLA` is not treated as standalone `PLA`, so Explorer displays
`PLA ePLA Matte BLACK`.

## Contributor guidance

- Put manufacturer/product-line wording in `name`.
- Put the authoritative material code in `material`.
- Do not add material to `name` unless it is part of the official product name.

## Migration policy

- Do not run repo-wide template prefixing.
- Do not reintroduce compiler-level material mutation.
- When editing a manufacturer file for other reasons, keep official naming intact.
