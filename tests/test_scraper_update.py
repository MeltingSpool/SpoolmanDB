"""Unit tests for the scraper's catalog merge, ``scripts/scraper/lib/update.py``.

The merge is the one part of the scraper that writes to the catalog, and it is
where the bugs have kept living: a null written where the schema wants a number,
a color written without the swatch the schema requires, fields dropped between
two entries that share a key. Everything here is a pure function call on
fixtures, so no test reaches the network or writes to ``filaments/``.
"""

import copy
import json
from pathlib import Path

import jsonschema

from scripts.scraper.lib.update import (
    _filament_path,
    _get_filename_for_manufacturer,
    merge_colors,
    merge_filament_data,
    update_local_data,
)

ROOT = Path(__file__).parent.parent


def _source_schema() -> dict:
    with (ROOT / "filaments.schema.json").open(encoding="utf-8") as f:
        return json.load(f)


def _filament(**overrides) -> dict:
    """A catalog entry with everything the schema requires, and nothing else."""
    filament = {
        "name": "{color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "D0021B"}],
    }
    filament.update(overrides)
    return filament


def _scraped(**overrides) -> dict:
    """A scraped entry, which carries None for whatever it did not publish.

    A scrape always has a density: ``expand_to_filament_entries`` fills the gap
    from the manufacturer's own page or from ``materials.json``, and the schema
    requires one.
    """
    entry = {
        "name": "{color_name}",
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "Red", "hex": "D0021B"}],
        "tolerance": None,
        "extruder_temp_range": None,
        "bed_temp_range": None,
        "country_of_origin": None,
    }
    entry.update(overrides)
    return entry


def _published_density(material: str) -> float:
    """The density materials.json publishes for a material.

    Read from the file rather than through the scraper's own lookup, so the test
    is not checking one function against another.
    """
    materials = json.loads((ROOT / "materials.json").read_text(encoding="utf-8"))
    return next(entry["density"] for entry in materials if entry["material"] == material)


def _validates(data: dict) -> list[str]:
    """Every way ``data`` fails the catalog schema, as messages."""
    validator = jsonschema.Draft202012Validator(_source_schema())
    return [f"{list(e.absolute_path)}: {e.message}" for e in validator.iter_errors(data)]


# ----------------------------------------------------------------------
# Filename
# ----------------------------------------------------------------------


def test_filename_is_the_transliterated_stem():
    # The validator warns when a file's stem is not the manufacturer it names,
    # so the two have to agree on the spelling of every manufacturer.
    assert _get_filename_for_manufacturer("123-3D") == "1233d"
    assert _get_filename_for_manufacturer("Prusament") == "prusament"
    assert _get_filename_for_manufacturer("Eryone") == "eryone"


def test_every_catalog_file_is_named_after_its_manufacturer():
    # The same rule the validator enforces, checked against the real catalog
    # rather than a fixture, so a manufacturer added with an awkward name is
    # caught here instead of by a warning in CI.
    for path in sorted((ROOT / "filaments").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        # The validator lower-cases the filename before comparing, so AmazonBasics
        # and amazonbasics are the same name to it.
        assert _get_filename_for_manufacturer(data["manufacturer"]) == path.stem.lower(), path.name


def test_a_mixed_case_catalog_file_is_found():
    # The stem is lower-cased but the file is not, so a run for AzureFilm has to
    # land on AzureFilm.json rather than beside it. Asserted on the name the
    # path resolves to rather than on whether one exists: a filesystem that
    # ignores case answers "yes" to both, so an existence check would pass here
    # and break on a case-sensitive one.
    assert _filament_path("AzureFilm").name == "AzureFilm.json"
    assert _filament_path("AmazonBasics").name == "AmazonBasics.json"
    assert _filament_path("Numakers").name == "Numakers.json"


def test_a_manufacturer_with_no_file_yet_gets_the_lower_cased_stem():
    # Nothing on disk to find, so the path a new file is written to is the stem.
    assert _filament_path("A Manufacturer That Is Not Here").name == "amanufacturerthatisnothere.json"


# ----------------------------------------------------------------------
# merge_colors
# ----------------------------------------------------------------------


def test_color_only_in_the_catalog_is_kept():
    # "Green" is one the scrape did not find, so it is kept as it was.
    merged = merge_colors(
        [{"name": "Red", "hex": "D0021B"}],
        [{"name": "Red", "hex": "D0021B"}, {"name": "Green", "hex": "2E7D32"}],
    )
    assert {"name": "Green", "hex": "2E7D32"} in merged
    assert len(merged) == 2


def test_scrape_fills_in_what_the_catalog_leaves_blank():
    merged = merge_colors(
        [{"name": "Red", "hex": "D0021B", "glow": True, "translucent": False}],
        [{"name": "Red", "hex": "D0021B"}],
    )
    assert merged == [{"name": "Red", "hex": "D0021B", "glow": True, "translucent": False}]


def test_a_scraped_sku_is_added_when_the_catalog_has_none():
    # A SKU the catalog is missing is worth having; one it has is the
    # contributor's and is left alone.
    merged = merge_colors(
        [{"name": "Red", "hex": "D0021B", "sku": ["DHM00147"]}],
        [{"name": "Red", "hex": "D0021B"}],
    )
    assert merged == [{"name": "Red", "hex": "D0021B", "sku": ["DHM00147"]}]


def test_catalog_wins_where_the_scrape_disagrees():
    # A name, a SKU and a swatch are what a contributor researched, so a scrape
    # that disagrees with any of them fills in around them instead.
    merged = merge_colors(
        [{"name": "Red", "hex": "FF0000", "sku": ["GUESS"], "glow": True}],
        [{"name": "Red", "hex": "D0021B", "sku": ["DHM00147"]}],
    )
    assert merged == [{"name": "Red", "hex": "D0021B", "sku": ["DHM00147"], "glow": True}]


def test_a_scrape_does_not_overwrite_a_field_the_catalog_already_has():
    # The same rule the filament merge follows: where the two disagree the
    # catalog wins, whatever the field is.
    merged = merge_colors(
        [{"name": "Red", "hex": "D0021B", "glow": False, "finish": "glossy"}],
        [{"name": "Red", "hex": "D0021B", "glow": True, "finish": "matte"}],
    )
    assert merged == [{"name": "Red", "hex": "D0021B", "glow": True, "finish": "matte"}]


def test_a_scraped_null_does_not_blank_a_catalog_field():
    merged = merge_colors(
        [{"name": "Red", "hex": "D0021B", "glow": None}],
        [{"name": "Red", "hex": "D0021B", "glow": True}],
    )
    assert merged == [{"name": "Red", "hex": "D0021B", "glow": True}]


def test_colors_are_matched_ignoring_punctuation_and_spacing():
    # 123-3D spells this color "Yellow green" on some products and "Yellow/Green"
    # on others. Matching on the exact string would add it as a second color.
    merged = merge_colors([{"name": "Yellow Green", "hex": "749629"}], [{"name": "Yellow/Green", "hex": "749629"}])
    assert len(merged) == 1
    assert merged[0]["name"] == "Yellow/Green"


def test_a_renamed_color_is_still_found_by_its_sku():
    # A name is what a contributor chose, and it can differ from the one the
    # manufacturer publishes. Matching on the name alone would add "Red" beside
    # the entry that is already this color, renamed to "Crimson".
    existing = [{"name": "Crimson", "hex": "D0021B", "sku": ["DHM00147"]}]
    scraped = [{"name": "Red", "hex": "D0021B", "sku": ["DHM00147"]}]
    merged = merge_colors(scraped, existing)
    assert [c["name"] for c in merged] == ["Crimson"]


def test_a_color_matched_by_sku_fills_in_what_the_catalog_left_blank():
    # Matching on the SKU makes it the same color, so the swatch the catalog did
    # not have is still worth taking.
    merged = merge_colors(
        [{"name": "Red", "hex": "D0021B", "sku": ["DHM00147", "DHM00148"]}],
        [{"name": "Crimson", "sku": ["DHM00147"]}],
    )
    assert len(merged) == 1
    assert merged[0]["hex"] == "D0021B"
    assert merged[0]["sku"] == ["DHM00147"]


def test_a_new_color_is_added_when_the_manufacturer_published_a_swatch():
    merged = merge_colors([{"name": "Blue", "hex": "0000AA"}], [{"name": "Red", "hex": "D0021B"}])
    assert [c["name"] for c in merged] == ["Red", "Blue"]


def test_a_new_color_without_a_swatch_is_skipped_and_reported(capsys):
    # The schema requires a hex on every color, so one without it would make the
    # catalog invalid rather than richer.
    merged = merge_colors([{"name": "Chartreuse"}], [{"name": "Red", "hex": "D0021B"}])
    assert [c["name"] for c in merged] == ["Red"]
    assert "skipped color 'Chartreuse'" in capsys.readouterr().out


def test_merge_colors_does_not_share_with_its_inputs():
    existing = [{"name": "Red", "hex": "D0021B"}]
    scraped = [{"name": "Blue", "hex": "0000AA"}]
    merged = merge_colors(scraped, existing)
    merged[0]["hex"] = "000000"
    assert existing == [{"name": "Red", "hex": "D0021B"}]
    assert scraped == [{"name": "Blue", "hex": "0000AA"}]


# ----------------------------------------------------------------------
# merge_filament_data
# ----------------------------------------------------------------------


def test_weights_are_merged_not_replaced():
    merged = merge_filament_data(
        _scraped(weights=[{"weight": 1000}, {"weight": 500}]),
        _filament(weights=[{"weight": 1000}]),
    )
    assert merged["weights"] == [{"weight": 1000}, {"weight": 500}]


def test_diameters_are_merged_not_replaced():
    merged = merge_filament_data(_scraped(diameters=[1.75, 2.85]), _filament(diameters=[1.75]))
    assert merged["diameters"] == [1.75, 2.85]


def test_scraped_fields_fill_only_what_the_catalog_leaves_blank():
    merged = merge_filament_data(
        _scraped(density=9.99, tolerance=0.05, country_of_origin="US"),
        _filament(density=1.24, tolerance=0.03),
    )
    # The catalog's researched values win; only the tolerance's absence is filled.
    assert merged["density"] == 1.24
    assert merged["tolerance"] == 0.03
    assert merged["country_of_origin"] == "US"


def test_a_null_scraped_field_is_not_written():
    merged = merge_filament_data(_scraped(tolerance=None), _filament())
    assert "tolerance" not in merged


def test_an_existing_null_is_dropped():
    merged = merge_filament_data(_scraped(), _filament(glow=None))
    assert "glow" not in merged


def test_merge_filament_data_does_not_edit_what_it_was_given():
    # It appends to the weights and diameters it finds, which are the caller's
    # own lists unless it copies them first.
    existing = _filament()
    before = copy.deepcopy(existing)
    merge_filament_data(_scraped(weights=[{"weight": 500}], diameters=[2.85]), existing)
    assert existing == before


# ----------------------------------------------------------------------
# update_local_data
# ----------------------------------------------------------------------


def test_a_filament_the_scrape_did_not_find_is_kept():
    kept = _filament(name="{color_name}", material="HIPS")
    updated = update_local_data([_scraped()], {"manufacturer": "123-3D", "filaments": [kept]})
    # The scrape's PLA is appended beside it; nothing is removed.
    assert [f for f in updated["filaments"] if f["material"] == "HIPS"] == [kept]
    assert len(updated["filaments"]) == 2


def test_the_manufacturer_is_carried_through():
    updated = update_local_data([], {"manufacturer": "123-3D", "filaments": []})
    assert updated["manufacturer"] == "123-3D"


def test_an_empty_scrape_leaves_every_catalog_file_unchanged():
    # The merge is the only part of the scraper that writes to the catalog, so
    # this is the check that it cannot quietly remove anything. Every real file
    # is run through it rather than a fixture: several entries share a key — a
    # product line whose colours were recorded in batches — and the ones the
    # scrape did not mention used to be dropped rather than kept.
    for path in sorted((ROOT / "filaments").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert update_local_data([], data) == data, path.name


def test_a_catalog_fed_back_as_its_own_scrape_changes_nothing():
    # The stronger form of the empty-scrape check: every real file is passed
    # back through the merge as its own scrape and must come out identical. The
    # merge used to fold entries that share a key into one, so a run that
    # scraped nothing new still rewrote the catalog — a 1 kg refill and a 1 kg
    # spool got the same key, and the refill was gone. Feeding the catalog back
    # is a scrape that publishes exactly what is there, so nothing may move.
    for path in sorted((ROOT / "filaments").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        scraped = copy.deepcopy(data["filaments"])
        assert update_local_data(scraped, data) == data, path.name


def test_an_entry_the_scrape_did_not_mention_is_kept_beside_its_neighbours():
    # Two entries share a key and the scrape names neither, so both are kept
    # exactly as they were rather than collapsed into the first.
    existing = {
        "manufacturer": "123-3D",
        "filaments": [
            _filament(name="Matte {color_name}", colors=[{"name": "Red", "hex": "AA0000"}]),
            _filament(name="Matte {color_name}", colors=[{"name": "Blue", "hex": "0000AA"}]),
        ],
    }
    updated = update_local_data([], existing)
    assert updated["filaments"] == existing["filaments"]


def test_a_colour_recorded_in_two_entries_keeps_its_skus_on_both():
    # The same colour in two entries that share a key. Combining the two would
    # move the second's SKUs and EANs onto the first and leave the second
    # thinner, so the merge does not combine them: the scraped data is added to
    # the one entry it matches and the other is left exactly as it was.
    existing = {
        "manufacturer": "123-3D",
        "filaments": [
            _filament(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}]),
            _filament(
                name="Bio {color_name}",
                colors=[{"name": "Red", "hex": "AA0000", "sku": ["DHM00147"], "eans": ["1234567890123"]}],
            ),
        ],
    }
    scraped = _scraped(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}])
    updated = update_local_data([scraped], existing)
    assert updated["filaments"] == existing["filaments"]


def test_a_new_filament_is_appended():
    updated = update_local_data([_scraped()], {"manufacturer": "123-3D", "filaments": []})
    assert len(updated["filaments"]) == 1
    assert updated["filaments"][0]["colors"] == [{"name": "Red", "hex": "D0021B"}]


def test_one_size_of_a_filament_the_catalog_lists_in_several_is_merged_into_it():
    # The catalog records this filament once, in the sizes it is sold in. A
    # scraper publishes one entry per size, and matching on the exact sizes
    # appended the 500g entry beside the catalog entry that already covers it.
    catalog = _filament(weights=[{"weight": 500}, {"weight": 1000}])
    updated = update_local_data(
        [_scraped(weights=[{"weight": 500}])], {"manufacturer": "123-3D", "filaments": [catalog]}
    )
    assert len(updated["filaments"]) == 1
    assert updated["filaments"][0]["weights"] == [{"weight": 500}, {"weight": 1000}]


def test_a_size_the_catalog_does_not_list_is_still_appended():
    # Covering is not the same as resembling: a 250g filament is not one of the
    # catalog's 500g and 1000g entries, and belongs beside them.
    catalog = _filament(weights=[{"weight": 500}, {"weight": 1000}])
    updated = update_local_data(
        [_scraped(weights=[{"weight": 250}])], {"manufacturer": "123-3D", "filaments": [catalog]}
    )
    assert [f["weights"] for f in updated["filaments"]] == [[{"weight": 500}, {"weight": 1000}], [{"weight": 250}]]


def test_a_size_two_entries_cover_is_appended_rather_than_guessed_between_them():
    # Folding a scrape into the wrong entry would put its colors on a filament
    # it was never published for, so an ambiguous cover is left alone.
    catalog = [
        _filament(name="Premium {color_name}", weights=[{"weight": 500}, {"weight": 1000}]),
        _filament(name="Premium {color_name}", weights=[{"weight": 500}, {"weight": 2000}]),
    ]
    updated = update_local_data(
        [_scraped(name="Premium {color_name}", weights=[{"weight": 500}])],
        {"manufacturer": "123-3D", "filaments": catalog},
    )
    assert len(updated["filaments"]) == 3


def test_a_colour_only_published_at_one_size_is_not_added_to_an_entry_listing_two(capsys):
    # CONTRIBUTING.md only allows grouping when every combination is actually
    # sold: the catalog entry lists 500 g and 1 kg, and the scrape published the
    # new colour at 500 g alone. Adding it would put a 1 kg variant in the
    # catalog that nobody confirmed, so it is left out and reported.
    catalog = _filament(weights=[{"weight": 500}, {"weight": 1000}])
    scraped = _scraped(weights=[{"weight": 500}], colors=[{"name": "Blue", "hex": "0000AA"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": [catalog]})
    assert len(updated["filaments"]) == 1
    assert [c["name"] for c in updated["filaments"][0]["colors"]] == ["Red"]
    assert "skipped color 'Blue'" in capsys.readouterr().out


def test_a_colour_confirmed_at_every_size_of_the_entry_is_added():
    # The same colour, published at both sizes the catalog lists: it is sold at
    # every combination, so it belongs in the entry.
    catalog = _filament(weights=[{"weight": 500}, {"weight": 1000}])
    scrapes = [
        _scraped(weights=[{"weight": 500}], colors=[{"name": "Blue", "hex": "0000AA"}]),
        _scraped(weights=[{"weight": 1000}], colors=[{"name": "Blue", "hex": "0000AA"}]),
    ]
    updated = update_local_data(scrapes, {"manufacturer": "123-3D", "filaments": [catalog]})
    assert len(updated["filaments"]) == 1
    assert [c["name"] for c in updated["filaments"][0]["colors"]] == ["Red", "Blue"]


def test_a_colour_published_at_every_size_of_one_scrape_is_added():
    # The exact-match case: one scrape that lists both sizes confirms the colour
    # at both, so the filter that guards the covering case leaves it alone.
    catalog = _filament(weights=[{"weight": 500}, {"weight": 1000}])
    scraped = _scraped(weights=[{"weight": 500}, {"weight": 1000}], colors=[{"name": "Blue", "hex": "0000AA"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": [catalog]})
    assert [c["name"] for c in updated["filaments"][0]["colors"]] == ["Red", "Blue"]


def test_nothing_is_written_where_the_scrape_published_nothing():
    # A scrape can have no tolerance. Writing the null would put a value in the
    # catalog the schema rejects.
    updated = update_local_data([_scraped(tolerance=None)], {"manufacturer": "123-3D", "filaments": []})
    assert "tolerance" not in updated["filaments"][0]
    assert _validates(updated) == []


def test_a_published_tolerance_is_written():
    updated = update_local_data([_scraped(tolerance=0.05)], {"manufacturer": "123-3D", "filaments": []})
    assert updated["filaments"][0]["tolerance"] == 0.05


def test_a_scrape_with_no_tolerance_still_matches_the_entry_that_has_one():
    # The tolerance used to be part of the key, so a scrape that could not read
    # one looked like a different filament: a second entry was appended beside
    # the one the catalog already held rather than merged into it.
    existing = {"manufacturer": "123-3D", "filaments": [_filament(tolerance=0.05)]}
    updated = update_local_data([_scraped(tolerance=None)], existing)
    assert len(updated["filaments"]) == 1
    # The catalog's own value is kept rather than blanked by the scrape's none.
    assert updated["filaments"][0]["tolerance"] == 0.05


def test_a_catalog_tolerance_is_not_overwritten_by_a_scrape():
    # The two disagree; the catalog is what a contributor researched.
    existing = {"manufacturer": "123-3D", "filaments": [_filament(tolerance=0.05)]}
    updated = update_local_data([_scraped(tolerance=0.03)], existing)
    assert len(updated["filaments"]) == 1
    assert updated["filaments"][0]["tolerance"] == 0.05


def test_a_spool_type_survives_the_rebuild():
    # The weights are rebuilt from the key as bare numbers, so the spool type a
    # scrape published has to be read back off the entries or it is lost.
    scraped = _scraped(weights=[{"weight": 1000, "spool_type": "plastic"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": []})
    assert updated["filaments"][0]["weights"] == [{"weight": 1000.0, "spool_type": "plastic"}]


def test_no_spool_type_is_invented_for_one_the_scrape_lacks():
    updated = update_local_data([_scraped(weights=[{"weight": 1000}])], {"manufacturer": "123-3D", "filaments": []})
    assert updated["filaments"][0]["weights"] == [{"weight": 1000.0}]


def test_a_refill_is_not_folded_into_the_spool_of_the_same_weight():
    # A 1 kg refill and a 1 kg spool are different products, and the key used
    # to read them as one: a scrape of the spool folded the refill into it,
    # losing the entry the scrape never mentioned. The spool type is part of
    # the match, so the refill stands on its own.
    existing = [
        _filament(weights=[{"weight": 1000, "spool_type": "plastic"}]),
        _filament(weights=[{"weight": 1000, "spool_type": "refill"}]),
    ]
    scraped = _scraped(weights=[{"weight": 1000, "spool_type": "plastic"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": existing})
    assert updated["filaments"] == existing


def test_a_new_filament_with_no_swatched_color_is_not_written(capsys):
    # Every color it scraped came without a swatch, so there is nothing here the
    # schema could hold. It is reported rather than written as an empty entry.
    scraped = _scraped(colors=[{"name": "Chartreuse"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": []})
    assert updated["filaments"] == []
    assert "skipped color 'Chartreuse'" in capsys.readouterr().out


def test_a_swatchless_color_is_dropped_from_a_filament_that_is_written():
    scraped = _scraped(colors=[{"name": "Red", "hex": "D0021B"}, {"name": "Chartreuse"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": []})
    assert [c["name"] for c in updated["filaments"][0]["colors"]] == ["Red"]


def test_filaments_sharing_a_key_are_not_combined():
    # Two entries share a key and the scrape names one of them. Whether the two
    # are one filament or two is a question for a person, not a merge: a 1 kg
    # refill and a 1 kg spool share a key, and folding them together would lose
    # the one the scrape never mentioned. The scrape is added to the entry it
    # matches and the other is left as it was.
    existing = [
        _filament(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}]),
        _filament(name="Bio {color_name}", colors=[{"name": "Blue", "hex": "0000AA"}]),
    ]
    scraped = _scraped(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": existing})
    assert updated["filaments"] == existing


def test_each_entry_sharing_a_key_keeps_the_fields_only_it_knew():
    # Not only physical properties: an entry carries its URLs, its SKU and its
    # editorial flags. A merge that folded two entries together would have to
    # carry all of them across; one that never folds them has nothing to carry,
    # and each entry keeps what it knew.
    existing = [
        _filament(
            name="Bio {color_name}",
            colors=[{"name": "Red", "hex": "AA0000"}],
            country_of_origin="GB",
            sds_url="https://example.test/bio-red.pdf",
            fill="wood",
        ),
        _filament(name="Bio {color_name}", colors=[{"name": "Blue", "hex": "0000AA"}], glow=True, translucent=True),
    ]
    scraped = _scraped(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}])
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": existing})
    assert updated["filaments"][0]["country_of_origin"] == "GB"
    assert updated["filaments"][0]["sds_url"] == "https://example.test/bio-red.pdf"
    assert updated["filaments"][0]["fill"] == "wood"
    assert updated["filaments"][1]["glow"] is True
    assert updated["filaments"][1]["translucent"] is True


def test_a_scrape_does_not_touch_the_entry_it_did_not_match():
    # The two entries disagree on a density both know. The scrape matched the
    # first, and even there the catalog's own value wins over the scrape's; the
    # second is not the scrape's to change at all.
    existing = [
        _filament(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}], density=1.24),
        _filament(name="Bio {color_name}", colors=[{"name": "Blue", "hex": "0000AA"}], density=9.99),
    ]
    scraped = _scraped(name="Bio {color_name}", colors=[{"name": "Red", "hex": "AA0000"}], density=2.58)
    updated = update_local_data([scraped], {"manufacturer": "123-3D", "filaments": existing})
    assert updated["filaments"][0]["density"] == 1.24
    assert updated["filaments"][1]["density"] == 9.99


def test_a_density_the_scrape_lacks_comes_from_materials_json():
    # CONTRIBUTING.md allows a density the manufacturer does not publish to come
    # from the material's default, so the entry is not written without one.
    updated = update_local_data([_scraped(density=None)], {"manufacturer": "123-3D", "filaments": []})
    assert updated["filaments"][0]["density"] == _published_density("PLA")
    assert _validates(updated) == []


def test_a_density_the_scrape_found_is_not_replaced():
    updated = update_local_data([_scraped(density=9.99)], {"manufacturer": "123-3D", "filaments": []})
    assert updated["filaments"][0]["density"] == 9.99


def test_a_material_with_no_density_anywhere_is_skipped_and_reported(capsys):
    # Neither the manufacturer nor materials.json has one, and the schema
    # requires it, so there is no entry to write.
    updated = update_local_data(
        [_scraped(material="PC/PBT", density=None)],
        {"manufacturer": "123-3D", "filaments": []},
    )
    assert updated["filaments"] == []
    assert "publishes a density" in capsys.readouterr().out


def test_a_merged_catalog_satisfies_the_schema():
    # The whole point of the merge: what it produces has to be a catalog the
    # schema accepts, or CI fails on a file nobody edited by hand.
    scraped = [
        _scraped(tolerance=0.05, extruder_temp_range=[210, 230], bed_temp_range=[40, 65], country_of_origin="GB"),
        _scraped(name="Bio {color_name}", material="PLA", density=1.24),
        _scraped(name="Matte {color_name}", material="PETG", density=1.27, finish="matte"),
    ]
    existing = {"manufacturer": "123-3D", "filaments": [_filament(colors=[{"name": "Red", "hex": "D0021B"}])]}
    updated = update_local_data(scraped, existing)
    assert _validates(updated) == []


def test_update_local_data_does_not_edit_what_it_was_given():
    existing = {"manufacturer": "123-3D", "filaments": [_filament(), _filament(name="Bio {color_name}")]}
    before = copy.deepcopy(existing)
    update_local_data([_scraped(weights=[{"weight": 500}])], existing)
    assert existing == before
