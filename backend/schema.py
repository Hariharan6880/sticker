"""
Scene-fit sticker pipeline — shared CSV schema / header mapping.

Single source of truth for the mapping between the human-friendly column
headers that show up in real exported CSVs and the canonical internal
field names the rest of the pipeline speaks.

Why this exists
---------------
SPEC.md describes the schema in canonical terms: `asset_id, photo_url,
text`. Real CSVs exported from upstream tools use friendlier labels
("Asset Code", "Profile Photo", "Name"). Rather than teach every module
about both vocabularies — or re-header every CSV by hand — every module
imports this one map and works purely in canonical field names.

When the `text`/address column arrives, add one line to HEADER_MAP and
(optionally) list it in the required/optional sets below. Nothing else
should need to change.
"""

# Real CSV header  ->  canonical internal field name.
# Header lookup is done case-insensitively and whitespace-trimmed (see
# canonical_field_for / normalize_row), so "Asset Code", "asset code",
# and " Asset Code " all resolve the same way.
HEADER_MAP = {
    "asset code": "asset_id",
    "asset_id": "asset_id",      # already-canonical header still accepted
    "profile photo": "photo_url",
    "photo_url": "photo_url",    # already-canonical header still accepted
    "name": "name",
    # "text" / address column: not present in current CSVs. When it
    # arrives, add its real header here, e.g. "address": "text".
}

# Canonical fields the pipeline currently requires to do any work.
# `name` is carried through for traceability but is not required, and
# `text` is deliberately absent for now (added later, per SPEC.md).
REQUIRED_FIELDS = ("asset_id", "photo_url")

# Canonical fields we keep if present but do not require.
OPTIONAL_FIELDS = ("name",)


def canonical_field_for(header):
    """Return the canonical field name for a raw CSV header, or None if
    the header is not one we recognize. Case-insensitive, trims spaces."""
    if header is None:
        return None
    return HEADER_MAP.get(header.strip().lower())


def map_fieldnames(fieldnames):
    """
    Given the raw header list from csv.DictReader.fieldnames, return:
        (canonical_by_raw, missing_required)
    where:
      - canonical_by_raw: {raw_header: canonical_field} for every
        recognized header.
      - missing_required: list of canonical REQUIRED_FIELDS that no
        header in the file maps to.
    """
    canonical_by_raw = {}
    for raw in fieldnames or []:
        canon = canonical_field_for(raw)
        if canon:
            canonical_by_raw[raw] = canon

    present = set(canonical_by_raw.values())
    missing_required = [f for f in REQUIRED_FIELDS if f not in present]
    return canonical_by_raw, missing_required


def normalize_row(row):
    """
    Translate one csv.DictReader row (keyed by raw headers) into a dict
    keyed by canonical field names, values whitespace-stripped.

    Unrecognized columns are dropped. Recognized-but-absent values become
    empty strings so downstream code can treat "missing" and "blank" the
    same way.
    """
    out = {}
    for raw_header, value in row.items():
        canon = canonical_field_for(raw_header)
        if canon is None:
            continue
        out[canon] = (value or "").strip()
    return out
