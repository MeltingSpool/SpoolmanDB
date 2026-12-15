from scripts.validate import check_colors, check_filament_name, check_multicolor_name, check_numbers


def test_check_filament_name_copies_lint_rules():
    errors, warnings = check_filament_name(
        "PLA",
        "PLA",
        "AzureFilm",
        1,
    )
    assert errors
    assert "is just the material" in errors[0][0]

    errors, warnings = check_filament_name(
        "Plus",
        "ABS",
        "AzureFilm",
        2,
    )
    assert errors
    assert "missing the {color_name} placeholder" in errors[0][0]

    errors, warnings = check_filament_name(
        "PolyLite PLA {color_name}",
        "PLA",
        "Polymaker",
        2,
    )
    assert not errors
    assert warnings
    assert "repeats the material name" in warnings[0][0]


def test_check_colors_copies_lint_rules():
    errors, warnings = check_colors(
        {
            "colors": [
                {"name": "{color_name}", "hex": "ffffff"},
            ]
        }
    )
    assert errors
    assert "contains {color_name}" in errors[0][0]

    errors, warnings = check_colors(
        {
            "colors": [
                {"name": "  White", "hex": "f0f0f0"},
                {"name": "White", "hex": "e0e0e0"},
            ]
        }
    )
    assert any("whitespace" in e[0] for e in errors)
    assert any("duplicate color name" in e[0] for e in errors)

    errors, warnings = check_colors(
        {
            "colors": [
                {"name": "Stripe", "hex": ["ff0001", "00ff01"]},
            ]
        }
    )
    assert errors
    assert "multi-color hex and multi_color_direction must be set together" in errors[0][0]

    errors, warnings = check_colors(
        {
            "multi_color_direction": "coaxial",
            "colors": [
                {"name": "Stripe", "hex": ["ff0001", "00ff01"]},
            ],
        }
    )
    assert not errors

    errors, warnings = check_colors(
        {
            "multi_color_direction": "coaxial",
            "colors": [
                {"name": "Solid", "hex": "ff0001"},
            ],
        }
    )
    assert errors
    assert "multi-color hex and multi_color_direction must be set together" in errors[0][0]

    errors, warnings = check_colors(
        {
            "colors": [
                {"name": "White", "hex": "808080"},
                {"name": "Black", "hex": "000000"},
            ]
        }
    )
    assert not errors
    assert len(warnings) == 1
    assert "pure CSS value" in warnings[0][0]


def test_check_numbers_copies_lint_rules():
    filament = {
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "White", "hex": "f0f0f0"}],
    }

    errors, warnings = check_numbers(filament)
    assert not errors

    errors, warnings = check_numbers(
        {
            **filament,
            "density": 0.9,
            "extruder_temp": 100,
            "bed_temp_range": [40, 80],
            "extruder_temp_range": [190, 230],
        }
    )
    assert any("outside the usual" in w[0] for w in warnings)
    assert any("is outside 150-450" in e[0] for e in errors)
    assert any("lies outside its own" in e[0] for e in errors)
    # Reversed ranges (min > max) are reported by check_source_data_semantics,
    # not check_numbers.

    errors, warnings = check_numbers(
        {
            **filament,
            "weights": [{"weight": 1000, "spool_weight": 60} for _ in range(50)],
            "colors": [{"name": f"Color {i}", "hex": "f0f0f0"} for i in range(4)],
        }
    )
    assert any("expands to" in w[0] for w in warnings)


def test_check_multicolor_name_warns_on_single_swatch():
    filament = {
        "name": "Multicolor {color_name}",
        "colors": [{"name": "Aurora", "hex": "aaccee"}],
    }
    errors, warnings = check_multicolor_name(filament)
    assert not errors
    assert len(warnings) == 1
    assert "implies multiple colors" in warnings[0][0]
    assert "single hex swatch" in warnings[0][0]


def test_check_multicolor_name_matches_spelling_variants():
    for name in (
        "Multicolor {color_name}",
        "Multi-Color {color_name}",
        "Multi Color {color_name}",
        "Multicolour {color_name}",
        "Gradient {color_name}",
        "Silk Rainbow {color_name}",
        "Chameleon Silk {color_name}",
        "Dual-Color Silk {color_name}",
        "Matte Tri Color {color_name}",
        "ECOFILA Bicolor {color_name}",
    ):
        errors, warnings = check_multicolor_name({"name": name, "colors": [{"name": "Candy", "hex": "745596"}]})
        assert not errors, name
        assert warnings, name
        assert "implies multiple colors" in warnings[0][0], name


def test_check_multicolor_name_silent_when_hexes_are_arrays():
    errors, warnings = check_multicolor_name(
        {
            "name": "Gradient {color_name}",
            "colors": [{"name": "Stripe", "hex": ["ff0001", "00ff01"]}],
        }
    )
    assert not errors
    assert not warnings


def test_check_multicolor_name_silent_for_plain_names():
    errors, warnings = check_multicolor_name(
        {
            "name": "PLA {color_name}",
            "colors": [{"name": "White", "hex": "f0f0f0"}],
        }
    )
    assert not errors
    assert not warnings


def test_check_multicolor_name_silent_for_lookalikes():
    # "Colorful" and "UV Shift" describe single-color products, not multi-color
    # spools, and must not match.
    for name in ("Still Colorful Recycled {color_name}", "Panchroma™ UV Shift {color_name}"):
        errors, warnings = check_multicolor_name({"name": name, "colors": [{"name": "Candy", "hex": "745596"}]})
        assert not errors, name
        assert not warnings, name


def test_check_multicolor_name_when_any_colorway_has_array():
    # One documented multi-color swatch is enough; the per-colorway single-vs-
    # array question belongs to check_colors, not here.
    errors, warnings = check_multicolor_name(
        {
            "name": "Rainbow {color_name}",
            "colors": [
                {"name": "Stripe", "hex": ["ff0001", "00ff01"]},
                {"name": "Solid", "hex": "e03c31"},
            ],
        }
    )
    assert not errors
    assert warnings
    assert "implies multiple colors" in warnings[0][0]
