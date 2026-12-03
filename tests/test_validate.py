from scripts.validate import check_filament_name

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
