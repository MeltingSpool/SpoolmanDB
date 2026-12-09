from scripts.validate import check_colors, check_filament_name, check_numbers

def test_check_filament_name_copies_lint_rules():
    errors, warnings = check_filament_name(
        "AzureFilm.json filaments[0]",
        "PLA",
        "PLA",
        "AzureFilm",
        1,
    )
    assert errors
    assert "is just the material" in errors[0][0]

    errors, warnings = check_filament_name(
        "AzureFilm.json filaments[1]",
        "Plus",
        "ABS",
        "AzureFilm",
        2,
    )
    assert errors
    assert "missing the {color_name} placeholder" in errors[0][0]

    errors, warnings = check_filament_name(
        "AzureFilm.json filaments[2]",
        "PolyLite PLA {color_name}",
        "PLA",
        "Polymaker",
        2,
    )
    assert not errors
    assert warnings
    assert "repeats the material name" in warnings[0][0]


def test_check_colors_copies_lint_rules():
    where = "AzureFilm.json filaments[0]"

    errors, warnings = check_colors(where, {
        "colors": [
            {"name": "{color_name}", "hex": "ffffff"},
        ]
    })
    assert errors
    assert "contains {color_name}" in errors[0][0]

    errors, warnings = check_colors(where, {
        "colors": [
            {"name": "  White", "hex": "f0f0f0"},
            {"name": "White", "hex": "e0e0e0"},
        ]
    })
    assert any("whitespace" in e[0] for e in errors)
    assert any("duplicate color name" in e[0] for e in errors)

    errors, warnings = check_colors(where, {
        "colors": [
            {"name": "Stripe", "hex": ["ff0001", "00ff01"]},
        ]
    })
    assert errors
    assert "multi-color hex and multi_color_direction must be set together" in errors[0][0]

    errors, warnings = check_colors(where, {
        "multi_color_direction": "coaxial",
        "colors": [
            {"name": "Stripe", "hex": ["ff0001", "00ff01"]},
        ]
    })
    assert not errors

    errors, warnings = check_colors(where, {
        "multi_color_direction": "coaxial",
        "colors": [
            {"name": "Solid", "hex": "ff0001"},
        ]
    })
    assert errors
    assert "multi-color hex and multi_color_direction must be set together" in errors[0][0]

    errors, warnings = check_colors(where, {
        "colors": [
            {"name": "White", "hex": "808080"},
            {"name": "Black", "hex": "000000"},
        ]
    })
    assert not errors
    assert len(warnings) == 1
    assert "pure CSS value" in warnings[0][0]


def test_check_numbers_copies_lint_rules():
    where = "AzureFilm.json filaments[0]"
    filament = {
        "material": "PLA",
        "density": 1.24,
        "weights": [{"weight": 1000}],
        "diameters": [1.75],
        "colors": [{"name": "White", "hex": "f0f0f0"}],
    }

    errors, warnings = check_numbers(where, filament)
    assert not errors

    errors, warnings = check_numbers(where, {
        **filament,
        "density": 0.9,
        "extruder_temp": 100,
        "bed_temp_range": [40, 80],
        "extruder_temp_range": [190, 230],
    })
    assert any("outside the usual" in w[0] for w in warnings)
    assert any("is outside 150-450" in e[0] for e in errors)
    assert any("lies outside its own" in e[0] for e in errors)
    # Reversed ranges (min > max) are reported by check_source_data_semantics,
    # not check_numbers.

    errors, warnings = check_numbers(where, {
        **filament,
        "weights": [{"weight": 1000, "spool_weight": 60} for _ in range(50)],
        "colors": [{"name": f"Color {i}", "hex": "f0f0f0"} for i in range(4)],
    })
    assert any("expands to" in w[0] for w in warnings)
