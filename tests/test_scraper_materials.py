"""Unit tests for the material reader, ``scripts/scraper/lib/materials.py``.

``material`` is the one field every scraper writes and no manufacturer states in
the shape the catalog wants, so a misread here is a mislabelled filament in the
catalog rather than a failed run. Everything here is a pure function call on a
string, so no test reaches the network.
"""

from scripts.scraper.lib.materials import default_density, parse_material


def _material(stated: str) -> str | None:
    return parse_material(stated)[0]


# ----------------------------------------------------------------------
# The material is the plastic plus its additive
# ----------------------------------------------------------------------


def test_a_bare_plastic_is_the_material():
    assert _material("PLA") == "PLA"
    assert _material("PETG") == "PETG"
    assert _material("PCTG") == "PCTG"


def test_a_fibre_written_in_the_same_word_is_part_of_the_material():
    # "PETG-CF" used to read as PETG: the suffix was only ever checked against
    # the flame-retardant and anti-static grades, so every fibre written in one
    # word was dropped and the filament was labelled with the plastic alone.
    assert _material("PETG-CF") == "PETG-CF"
    assert _material("PLA-CF10") == "PLA-CF10"
    assert _material("PA6-CF15") == "PA6-CF15"
    assert _material("ASA-GF") == "ASA-GF"


def test_a_fibre_written_as_a_separate_word_is_part_of_the_material():
    assert _material("PLA CF10") == "PLA-CF10"
    assert _material("ASA CF10") == "ASA-CF10"
    assert _material("PC CF") == "PC-CF"


def test_a_shore_hardness_is_part_of_the_material():
    assert _material("TPU-95A") == "TPU-95A"
    assert _material("TPU 85A") == "TPU-85A"


def test_a_flame_retardant_grade_joins_with_a_plus():
    assert _material("ASA-FR") == "ASA+FR"
    assert _material("PLA-FR") == "PLA+FR"


def test_a_grade_that_is_not_a_modifier_is_left_out_of_the_material():
    # "Satin" and "Pro" name a product line, not a plastic, so they stay behind
    # in the title rather than becoming part of the material.
    assert _material("PLA Satin") == "PLA"
    assert _material("ABS Pro") == "ABS"
    assert _material("PLA High Speed") == "PLA"


# ----------------------------------------------------------------------
# Spellings the review found
# ----------------------------------------------------------------------


def test_a_plus_grade_is_its_own_material():
    # materials.json lists PLA+ and ABS+ as materials of their own, so a
    # manufacturer writing "PLA+" has stated a material, not a plastic with a
    # mark on it. The plus used to be cut off by the tokenizer.
    assert _material("PLA+") == "PLA+"
    assert _material("ABS+") == "ABS+"


def test_a_word_that_is_not_a_shore_hardness_is_not_read_as_one():
    # "3D" matched the old shore-hardness pattern, so "PLA for 3D printing"
    # came back as the material PLA-3D, which no catalog lists.
    assert _material("PLA for 3D printing") == "PLA"


def test_a_recycled_plastic_is_read_as_the_plastic():
    # "rPLA" used to name no material at all, so the product was skipped.
    assert _material("rPLA") == "PLA"


def test_a_recycled_plastic_is_flagged_so_the_caller_can_name_it():
    # The "r" is stripped from the title along with the material, so a caller
    # that did nothing else would fold a recycled black into a regular one. The
    # flag is what lets the catalog keep the two apart with "Recycled {color}".
    assert parse_material("rPLA")[2] is True
    assert parse_material("rPETG")[2] is True
    assert parse_material("rPLA-CF10")[2] is True
    # A plastic with no "r" in front is not recycled, and neither is a word that
    # merely starts with an "r" without naming a plastic behind it.
    assert parse_material("PLA")[2] is False
    assert parse_material("Rainbow")[2] is False
    # "Recycled PLA" says it in a word the title keeps, so the caller reads the
    # name off the title and does not need the flag.
    assert parse_material("Recycled PLA")[2] is False


def test_a_blend_is_its_own_material_whatever_order_it_is_written_in():
    # The plus used to be cut off by the tokenizer, so "PC+ABS" never reached
    # the blend table and came back as the plastic PC.
    assert _material("PC+ABS") == "PC+ABS"
    assert _material("PC-ABS") == "PC+ABS"
    assert _material("PC/ABS") == "PC+ABS"
    assert _material("PC-ABS FR V0") == "PC+ABS"


def test_a_pc_pbt_blend_is_read_as_the_blend_not_as_pc():
    # "PC/PBT" used to come back as the plastic PC with the word PBT left over,
    # which is a different material and would quietly mislabel the filament.
    assert _material("PC/PBT") == "PC+PBT"
    assert _material("PC-PBT") == "PC+PBT"
    assert _material("PC+PBT") == "PC+PBT"


# ----------------------------------------------------------------------
# What it will not guess
# ----------------------------------------------------------------------


def test_a_string_that_names_no_plastic_names_no_material():
    # A caller with no material has nothing to record and skips the product
    # rather than falling back to a plastic it was never told about.
    assert _material("") is None
    assert _material("Satin") is None
    assert _material("Pro") is None


def test_a_product_title_still_yields_the_plastic():
    # Some products publish no specification table, so the title is read.
    assert _material("123-3D PETG Filament Transparent Clear 1.75mm 2.3kg") == "PETG"
    assert _material("123-3D TPU 85A Glow in the Dark Filament 1.75mm 0.5kg") == "TPU-85A"


def test_the_words_naming_the_material_are_handed_back():
    # The caller strips these out of the title to leave the product line.
    assert parse_material("PLA-CF10")[1] == ["PLA-CF10"]
    assert parse_material("PLA CF10")[1] == ["PLA", "CF10"]


# ----------------------------------------------------------------------
# The densities
# ----------------------------------------------------------------------


def test_a_grade_falls_back_to_the_plastic_underneath_it():
    # A grade the catalog does not list on its own is covered by the plastic.
    assert default_density("PLA-CF99") == default_density("PLA")
    assert default_density("PLA") is not None
