"""Pure-Python schema mapping logic for VectorForge.

Nothing in this module imports QGIS, so it can be unit-tested with any
Python 3 interpreter. Field definitions are passed around as plain dicts:

    {"name": str, "type": int, "type_name": str, "length": int,
     "precision": int, "sub_type": int}
"""

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence

NONE_LABEL = "<None>"

# Fields that native:mergevectorlayers appends to the merged output.
MERGE_TRACKING_FIELDS = ("layer", "path")

# Names that clash with the GeoPackage primary key column.
GPKG_RESERVED = ("fid",)

SHAPEFILE_MAX_FIELD_LEN = 10

_NORMALIZE_RE = re.compile(r"[^0-9a-z]+")
_VALID_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class MappingRow:
    """One row of the side-by-side mapping table."""

    primary_field: str
    secondary_field: Optional[str] = None  # None means map to NULL
    output_name: str = ""
    include: bool = True

    def __post_init__(self):
        if not self.output_name:
            self.output_name = self.primary_field
        if self.secondary_field == NONE_LABEL or self.secondary_field == "":
            self.secondary_field = None


@dataclass
class ValidationResult:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def normalize_name(name: str) -> str:
    """Lower-case and strip every non-alphanumeric char ("Road_Name" -> "roadname")."""
    return _NORMALIZE_RE.sub("", (name or "").lower())


def auto_match(primary_fields: Sequence[str], secondary_fields: Sequence[str],
               fuzzy: bool = True) -> Dict[str, Optional[str]]:
    """Match each primary field to a secondary field.

    Priority: exact match, then case-insensitive, then (optionally) a
    normalized match that ignores case, spaces, dashes and underscores.
    Each secondary field is used at most once.
    """
    result: Dict[str, Optional[str]] = {p: None for p in primary_fields}
    used = set()

    def _pass(key_fn):
        lookup: Dict[str, str] = {}
        for s in secondary_fields:
            if s in used:
                continue
            lookup.setdefault(key_fn(s), s)
        for p in primary_fields:
            if result[p] is not None:
                continue
            cand = lookup.get(key_fn(p))
            if cand is not None and cand not in used:
                result[p] = cand
                used.add(cand)

    _pass(lambda n: n)
    _pass(lambda n: n.lower())
    if fuzzy:
        _pass(normalize_name)
    return result


def build_rows(primary_fields: Sequence[str], secondary_fields: Sequence[str],
               previous: Optional[Iterable[MappingRow]] = None) -> List[MappingRow]:
    """Build mapping rows, keeping user edits (output name / include) from
    ``previous`` rows when the same primary field still exists."""
    prev = {r.primary_field: r for r in (previous or [])}
    matches = auto_match(primary_fields, secondary_fields)
    rows = []
    for p in primary_fields:
        old = prev.get(p)
        rows.append(MappingRow(
            primary_field=p,
            secondary_field=matches[p],
            output_name=old.output_name if old else p,
            include=old.include if old else True,
        ))
    return rows


def validate_mapping(rows: Sequence[MappingRow], output_ext: str = ".gpkg",
                     secondary_fields: Optional[Sequence[str]] = None,
                     drop_tracking_fields: bool = True) -> ValidationResult:
    """Check the mapping before running the merge."""
    res = ValidationResult()
    output_ext = (output_ext or "").lower()
    included = [r for r in rows if r.include]
    if not included:
        res.errors.append("No fields are included. Tick at least one 'Include' checkbox.")
        return res

    seen: Dict[str, str] = {}
    for r in included:
        name = (r.output_name or "").strip()
        label = f"'{r.primary_field}'"
        if not name:
            res.errors.append(f"Output name for {label} is empty.")
            continue
        if not _VALID_NAME_RE.match(name):
            res.warnings.append(
                f"Output name '{name}' contains spaces or special characters; "
                "some formats/tools may rename it.")
        key = name.lower()
        if key in seen:
            res.errors.append(
                f"Duplicate output name '{name}' (from {label} and '{seen[key]}').")
        else:
            seen[key] = r.primary_field
        if output_ext == ".shp" and len(name) > SHAPEFILE_MAX_FIELD_LEN:
            res.errors.append(
                f"Output name '{name}' is longer than {SHAPEFILE_MAX_FIELD_LEN} "
                "characters (Shapefile limit).")
        if output_ext == ".gpkg" and key in GPKG_RESERVED:
            res.errors.append(f"Output name '{name}' is reserved in GeoPackage.")
        if drop_tracking_fields and key in MERGE_TRACKING_FIELDS:
            res.errors.append(
                f"Output name '{name}' clashes with the merge tracking field; "
                "rename it or keep source info fields.")
        if secondary_fields is not None and r.secondary_field is not None \
                and r.secondary_field not in secondary_fields:
            res.errors.append(
                f"Secondary field '{r.secondary_field}' mapped to {label} "
                "no longer exists in the 2nd layer.")

    if all(r.secondary_field is None for r in included):
        res.warnings.append(
            "No 2nd-layer fields are mapped; its features will have only NULL attributes.")
    return res


def quote_field(name: str) -> str:
    """Quote a field name for a QGIS expression (embedded quotes are doubled)."""
    return '"' + name.replace('"', '""') + '"'


def _mapping_entry(defn: dict, out_name: str, expression: str) -> dict:
    return {
        "expression": expression,
        "name": out_name,
        "type": int(defn.get("type", 10)),
        "type_name": defn.get("type_name", ""),
        "length": int(defn.get("length", 0) or 0),
        "precision": int(defn.get("precision", 0) or 0),
        "sub_type": int(defn.get("sub_type", 0) or 0),
    }


def build_refactor_mapping(rows: Sequence[MappingRow], primary_defs: Dict[str, dict],
                           side: str) -> List[dict]:
    """Build the FIELDS_MAPPING list for ``native:refactorfields``.

    Both sides share the primary layer's field definitions so the merged
    schema is consistent. ``side`` is "primary" or "secondary".
    """
    if side not in ("primary", "secondary"):
        raise ValueError("side must be 'primary' or 'secondary'")
    mapping = []
    for r in rows:
        if not r.include:
            continue
        defn = primary_defs.get(r.primary_field)
        if defn is None:
            raise KeyError(f"No field definition for primary field '{r.primary_field}'")
        if side == "primary":
            expr = quote_field(r.primary_field)
        else:
            expr = quote_field(r.secondary_field) if r.secondary_field else "NULL"
        mapping.append(_mapping_entry(defn, r.output_name.strip(), expr))
    return mapping
