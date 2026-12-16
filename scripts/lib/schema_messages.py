"""Human-friendly messages for JSON schema errors.

The default jsonschema messages quote raw patterns and dump whole enums (the
250-entry ISO 3166-1 list, for one); these rephrase the common constraints in
the contributor's terms and surface the schema's own $comment — or a short
field note — as the hint.
"""

import re

# jsonschema type names, phrased the way the docs describe them.
_TYPE_PHRASES = {
    "array": "an array",
    "boolean": "true or false",
    "integer": "a whole number",
    "null": "null",
    "number": "a number",
    "object": "an object",
    "string": "a string",
}

# The Python type standing behind each name above, for the "got X" clause.
_PYTHON_TYPES = {
    bool: "boolean",
    dict: "object",
    float: "number",
    int: "integer",
    list: "array",
    str: "string",
    type(None): "null",
}

# The source schema lists 250 codes and the compiled one only checks the
# pattern; both get this rather than jsonschema's raw dump.
_COUNTRY_CODE = "country_of_origin {!r} is not a valid ISO 3166-1 alpha-2 code"

# Guidance for fields the schema does not document with a $comment. The
# schema's own $comment wins when it has one, so this only fills the gaps.
_FIELD_NOTES = {
    "bed_temp": "the bed temperature in °C",
    "colors": "the colorways this filament is sold in",
    "density": "the density in g/cm³, e.g. 1.24",
    "diameters": "the filament diameters in mm, e.g. [1.75]",
    "extruder_temp": "the extruder temperature in °C",
    "filaments": "the filaments this file describes",
    "manufacturer": "the filament manufacturer, e.g. 'Polymaker'",
    "material": "the material name, e.g. 'PLA', 'PETG' or 'TPU-95A'",
    "spool_weight": "the empty spool weight in grams",
    "weight": "the spool weight in grams",
    "weights": 'the spool weight options, e.g. [{"weight": 1000}]',
}

_REQUIRED_PROPERTY = re.compile(r"^'(.+)' is a required property$")


def _json_value(value) -> str:
    """Render a JSON value for error messages (null/true/false, not Python spellings)."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    return repr(value)


def plural(n: int, word: str) -> str:
    """Count with a noun, singularising at one. Shared with the validator's summary."""
    if n == 1:
        return f"1 {word}"
    if word.endswith("y"):
        return f"{n} {word[:-1]}ies"
    return f"{n} {word}s"


def _field_of(error) -> str | None:
    """The property an error is about, when the error names one."""
    if error.validator == "required":
        match = _REQUIRED_PROPERTY.match(error.message)
        return match.group(1) if match else None
    for part in reversed(error.absolute_path):
        if isinstance(part, str):
            return part
    return None


def schema_error_parts(error) -> tuple[str, str | None]:
    """Rewrite one jsonschema error into a (message, hint) pair."""
    field = _field_of(error)
    subject = field if field is not None else "the file"
    hint = error.schema.get("$comment")
    if hint is None and field is not None:
        hint = _FIELD_NOTES.get(field)
    kind = error.validator

    if kind == "required":
        if field is None:
            return error.message, None
        return f"missing required field {field!r}", hint

    if kind == "type":
        expected = error.validator_value
        if isinstance(expected, str):
            expected = [expected]
        expected_text = " or ".join(_TYPE_PHRASES.get(t, t) for t in expected)
        json_type = _PYTHON_TYPES.get(type(error.instance), type(error.instance).__name__)
        actual = _TYPE_PHRASES.get(json_type, json_type)
        return f"{subject} must be {expected_text}, got {actual}", hint

    if kind == "enum":
        if field == "country_of_origin":
            return _COUNTRY_CODE.format(error.instance), hint
        values = error.validator_value
        if len(values) <= 6:
            listed = ", ".join(_json_value(v) for v in values)
            return f"{subject} must be one of: {listed}", hint
        return f"{subject} {error.instance!r} is not one of the allowed values", hint

    if kind == "pattern":
        if field == "country_of_origin":
            return _COUNTRY_CODE.format(error.instance), hint
        if field == "material":
            return f"material {error.instance!r} is not a valid material name", hint
        if field == "hex":
            return (
                f"hex {error.instance!r} is not a valid hex color",
                "six hex digits (RRGGBB) or eight (RRGGBBAA), e.g. 'FF0000'",
            )
        if field == "eans":
            return (
                f"eans entry {error.instance!r} is not a valid barcode",
                "EAN/GTIN barcodes are 8, 12, 13 or 14 digits",
            )
        if field in ("sds_url", "tds_url"):
            return f"{field} must start with http:// or https://", hint
        if field == "id":
            return f"id {error.instance!r} must not contain whitespace", hint
        return f"{subject} {error.instance!r} does not match the required format", hint

    if kind == "format":
        if error.validator_value == "uri":
            return f"{subject} is not a valid URL", hint
        return error.message, None

    if kind == "additionalProperties":
        unexpected = re.findall(r"'([^']+)'", error.message)
        if len(unexpected) == 1:
            message = f"unexpected field {unexpected[0]!r}"
        else:
            message = "unexpected fields " + ", ".join(repr(u) for u in unexpected)
        allowed = sorted(error.schema.get("properties", {}))
        return message, f"allowed fields: {', '.join(allowed)}" if allowed else None

    if kind in ("minItems", "maxItems"):
        low = error.schema.get("minItems")
        high = error.schema.get("maxItems")
        if low is not None and low == high:
            return f"{subject} must have exactly {plural(low, 'entry')}", hint
        if kind == "minItems":
            return f"{subject} must have at least {plural(low, 'entry')}", hint
        return f"{subject} must have at most {plural(high, 'entry')}", hint

    if kind == "uniqueItems":
        return f"{subject} must not contain duplicate entries", hint

    if kind == "exclusiveMinimum":
        return f"{subject} must be greater than {error.validator_value}", hint
    if kind == "minimum":
        return f"{subject} must be at least {error.validator_value}", hint

    if kind == "minLength":
        if error.absolute_path and isinstance(error.absolute_path[-1], int):
            return f"{subject} entries must not be empty", hint
        return f"{subject} must not be empty", hint

    if kind == "const":
        return f"{subject} must be {_json_value(error.validator_value)}", hint

    return error.message, None
