"""Attribute Editor logic (pure Python, unit-testable).

Two kinds of edits:

* **Schema edits** (rename / retype / reorder / delete fields) become a
  ``native:refactorfields`` mapping, so they always write a new output.
* **Value operations** (fill NULLs, find & replace, trim, case, auto-ID,
  area/length, X/Y) are queued dicts. Text operations are applied here by
  ``apply_value_op``; geometry operations are computed on the QGIS side.
"""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .mapper import quote_field

# QVariant type ids used by QgsField (stable between Qt5 and Qt6 QGIS builds).
FIELD_TYPES = {
    "Text": (10, "string"),
    "Integer": (2, "integer"),
    "Integer64": (4, "integer64"),
    "Decimal": (6, "double"),
    "Date": (14, "date"),
    "DateTime": (16, "datetime"),
    "Boolean": (1, "boolean"),
}
TYPE_BY_ID = {v[0]: k for k, v in FIELD_TYPES.items()}

# Operation ids
FILL_NULL = "fill_null"
REPLACE = "replace"
TRIM = "trim"
CASE = "case"
AUTO_ID = "auto_id"
MEASURE = "measure"
XY = "xy"

OPERATIONS = (
    (FILL_NULL, "Fill NULL values"),
    (REPLACE, "Find && replace"),
    (TRIM, "Trim spaces"),
    (CASE, "Change case"),
    (AUTO_ID, "Auto ID / numbering"),
    (MEASURE, "Add area / length / perimeter"),
    (XY, "Add X / Y of centroid"),
)
TEXT_OPS = {FILL_NULL, REPLACE, TRIM, CASE}

# Measurement units: factor from square meters / meters.
AREA_UNITS = {"m²": 1.0, "ha": 1e-4, "km²": 1e-6, "acre": 1 / 4046.8564224,
              "ft²": 1 / 0.09290304, "mi²": 1 / 2589988.110336}
LENGTH_UNITS = {"m": 1.0, "km": 1e-3, "ft": 1 / 0.3048, "mi": 1 / 1609.344,
                "yd": 1 / 0.9144, "nmi": 1 / 1852.0}


# ------------------------------------------------------------------ schema
@dataclass
class FieldRow:
    source: Optional[str]   # original field name (None never happens in UI)
    name: str
    type_key: str
    length: int = 0
    precision: int = 0
    delete: bool = False


def rows_from_defs(defs: Dict[str, dict]) -> List[FieldRow]:
    out = []
    for name, d in defs.items():
        key = TYPE_BY_ID.get(int(d.get("type", 10)), "Text")
        out.append(FieldRow(name, name, key, int(d.get("length", 0) or 0),
                            int(d.get("precision", 0) or 0)))
    return out


def schema_changed(rows: Sequence[FieldRow], defs: Dict[str, dict]) -> bool:
    """True if rows differ from the layer's fields (any rename / type /
    length / delete / order change)."""
    if [r.source for r in rows] != list(defs):
        return True
    for r in rows:
        d = defs[r.source]
        orig_key = TYPE_BY_ID.get(int(d.get("type", 10)), "Text")
        if r.delete or r.name != r.source or r.type_key != orig_key:
            return True
        if int(d.get("length", 0) or 0) != r.length or \
                int(d.get("precision", 0) or 0) != r.precision:
            return True
    return False


def validate_schema(rows: Sequence[FieldRow], output_ext: str = ".gpkg") -> List[str]:
    errs = []
    kept = [r for r in rows if not r.delete]
    if not kept:
        errs.append("At least one field must be kept.")
    seen = {}
    for r in kept:
        if not r.name.strip():
            errs.append(f"Field '{r.source}' has an empty new name.")
            continue
        low = r.name.strip().lower()
        if low in seen:
            errs.append(f"Field name '{r.name}' is used twice.")
        seen[low] = True
        if output_ext.lower() == ".shp" and len(r.name.strip()) > 10:
            errs.append(f"'{r.name}' is longer than 10 characters (Shapefile limit).")
        if low in ("fid", "ogc_fid") and output_ext.lower() == ".gpkg" \
                and r.type_key not in ("Integer", "Integer64"):
            errs.append(f"'{r.name}' is reserved in GeoPackage for an integer id.")
    return errs


def refactor_mapping(rows: Sequence[FieldRow]) -> List[dict]:
    """Mapping for ``native:refactorfields`` (deleted rows left out)."""
    out = []
    for r in rows:
        if r.delete:
            continue
        tid, tname = FIELD_TYPES[r.type_key]
        out.append({"name": r.name.strip(), "type": tid, "type_name": tname,
                    "length": int(r.length), "precision": int(r.precision),
                    "sub_type": 0, "expression": quote_field(r.source)})
    return out


# ------------------------------------------------------------ value ops
def describe(op: dict) -> str:
    kind = op.get("op")
    f = op.get("field", "")
    if kind == FILL_NULL:
        return f"Fill NULLs in '{f}' with {op.get('value')!r}"
    if kind == REPLACE:
        how = "regex " if op.get("regex") else ""
        return f"Replace {how}{op.get('find')!r} → {op.get('replace')!r} in '{f}'"
    if kind == TRIM:
        return f"Trim spaces in '{f}'"
    if kind == CASE:
        return f"{str(op.get('mode', 'upper')).title()} case in '{f}'"
    if kind == AUTO_ID:
        return f"Number '{f}' from {op.get('start', 1)} step {op.get('step', 1)}"
    if kind == MEASURE:
        how = "ellipsoidal" if op.get("method", "ellipsoid") == "ellipsoid" else "planar"
        return f"{str(op.get('what')).title()} in {op.get('unit')} ({how}) → '{f}'"
    if kind == XY:
        crs = "WGS 84" if op.get("wgs84") else "layer CRS"
        return f"Centroid X/Y ({crs}) → '{op.get('x_field')}', '{op.get('y_field')}'"
    return str(op)


def validate_op(op: dict, existing_fields: Sequence[str]) -> Optional[str]:
    kind = op.get("op")
    if kind in TEXT_OPS:
        if op.get("field") not in existing_fields:
            return f"Field '{op.get('field')}' does not exist."
        if kind == REPLACE:
            if not op.get("find"):
                return "Enter the text to find."
            if op.get("regex"):
                try:
                    re.compile(op["find"])
                except re.error as exc:
                    return f"Invalid regular expression: {exc}"
        return None
    if kind in (AUTO_ID, MEASURE):
        return None if str(op.get("field", "")).strip() else "Enter a field name."
    if kind == XY:
        if not str(op.get("x_field", "")).strip() or not str(op.get("y_field", "")).strip():
            return "Enter the X and Y field names."
        if op["x_field"].strip().lower() == op["y_field"].strip().lower():
            return "X and Y field names must differ."
        return None
    return f"Unknown operation {kind!r}."


def new_fields(ops: Sequence[dict], existing: Sequence[str]) -> List[tuple]:
    """``(name, type_key)`` for target fields the ops need that don't exist yet."""
    have = {n.lower() for n in existing}
    out = []

    def _want(name, key):
        name = name.strip()
        if name and name.lower() not in have:
            have.add(name.lower())
            out.append((name, key))

    for op in ops:
        kind = op.get("op")
        if kind == AUTO_ID:
            _want(op["field"], "Integer64")
        elif kind == MEASURE:
            _want(op["field"], "Decimal")
        elif kind == XY:
            _want(op["x_field"], "Decimal")
            _want(op["y_field"], "Decimal")
    return out


def _is_null(v) -> bool:
    if v is None:
        return True
    try:  # QVariant NULL in QGIS
        return v.isNull()  # type: ignore[attr-defined]
    except AttributeError:
        return False


def apply_value_op(value, op: dict):
    """New value for a text operation (returns ``value`` unchanged if n/a)."""
    kind = op.get("op")
    if kind == FILL_NULL:
        if _is_null(value) or (isinstance(value, str) and op.get("blank_too")
                               and not value.strip()):
            return op.get("value")
        return value
    if _is_null(value):
        return value
    if kind == TRIM:
        return " ".join(value.split()) if isinstance(value, str) and op.get("inner") \
            else (value.strip() if isinstance(value, str) else value)
    if kind == CASE:
        if not isinstance(value, str):
            return value
        mode = op.get("mode", "upper")
        if mode == "upper":
            return value.upper()
        if mode == "lower":
            return value.lower()
        if mode == "title":
            return value.title()
        if mode == "sentence":
            return value[:1].upper() + value[1:].lower()
        return value
    if kind == REPLACE:
        text = value if isinstance(value, str) else str(value)
        flags = 0 if op.get("case", False) else re.IGNORECASE
        pattern = op["find"] if op.get("regex") else re.escape(op["find"])
        rep = op.get("replace", "")
        if not op.get("regex"):
            rep = rep.replace("\\", "\\\\")
        new = re.sub(pattern, rep, text, flags=flags)
        return new if (new != text or isinstance(value, str)) else value
    return value


def convert_area(m2: float, unit: str) -> float:
    return m2 * AREA_UNITS[unit]


def convert_length(m: float, unit: str) -> float:
    return m * LENGTH_UNITS[unit]


def units_for(what: str) -> List[str]:
    return list(AREA_UNITS) if what == "area" else list(LENGTH_UNITS)
