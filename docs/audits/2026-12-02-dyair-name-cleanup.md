# DYAIR name cleanup

Starting catalog commit: `1b8b88d9522b74f410871e84679d4de0781e553f`.

The owner-approved source edit changes the PLA name template from
`PLA++ {color_name}` to `++ {color_name}`. The material remains `PLA`; colors,
packaging, and all other filament metadata are unchanged. This removes the
material token from the product name because the authoritative material is
already published separately.

The five generated public IDs change because the compiled name is part of the
ID. Each old ID is retired as a rename and mapped one-to-one to its new ID.
This is a naming cleanup, not a claim of new manufacturer evidence; the source
SHA records the starting catalog state used for the migration.

| Retired ID | Replacement ID |
| --- | --- |
| `dyair_pla_pla++black_1000_175_p` | `dyair_pla_++black_1000_175_p` |
| `dyair_pla_pla++blue_1000_175_p` | `dyair_pla_++blue_1000_175_p` |
| `dyair_pla_pla++grey_1000_175_p` | `dyair_pla_++grey_1000_175_p` |
| `dyair_pla_pla++red_1000_175_p` | `dyair_pla_++red_1000_175_p` |
| `dyair_pla_pla++white_1000_175_p` | `dyair_pla_++white_1000_175_p` |

The machine-readable reviewed cleanup record is in
[`2026-12-02-dyair-name-cleanup.json`](./2026-12-02-dyair-name-cleanup.json).
