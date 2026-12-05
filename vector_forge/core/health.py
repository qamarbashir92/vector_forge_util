"""Layer Health Check: report model and pure checks (unit-testable).

The QGIS side (``health_scan_job``) reads every feature once in a background
task and fills a ``HealthReport``. Pure helpers here judge the CRS, find
all-NULL fields and build the report rows shown in the UI.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# Check ids (also the row keys in the UI).
INVALID = "invalid"
EMPTY = "empty"
DUP_GEOM = "dup_geom"
DUP_KEY = "dup_key"
MULTIPART = "multipart"
CRS = "crs"
NULL_FIELDS = "null_fields"

CHECK_LABELS = {
    INVALID: "Invalid geometries",
    EMPTY: "Null / empty geometries",
    DUP_GEOM: "Duplicate geometries",
    DUP_KEY: "Duplicate key values",
    MULTIPART: "Single / multi part mix",
    CRS: "Coordinate reference system",
    NULL_FIELDS: "Fields that are always NULL",
}

OK, WARN, ERROR, INFO = "ok", "warn", "error", "info"


@dataclass
class CheckRow:
    key: str
    count: Optional[int]          # None = not a countable check
    status: str                   # ok / warn / error / info
    message: str
    fids: List[int] = field(default_factory=list)
    action: str = ""              # label of the fix button, "" = none
    extra: list = field(default_factory=list)  # e.g. field names to drop

    @property
    def label(self) -> str:
        return CHECK_LABELS.get(self.key, self.key)


@dataclass
class HealthReport:
    layer_name: str = ""
    feature_count: int = 0
    rows: List[CheckRow] = field(default_factory=list)

    def row(self, key: str) -> Optional[CheckRow]:
        return next((r for r in self.rows if r.key == key), None)

    def problems(self) -> List[CheckRow]:
        return [r for r in self.rows if r.status in (WARN, ERROR)]

    def as_csv_rows(self) -> List[List[str]]:
        out = [["check", "count", "status", "message", "feature_ids"]]
        for r in self.rows:
            out.append([r.label, "" if r.count is None else str(r.count), r.status,
                        r.message, " ".join(str(f) for f in r.fids[:5000])])
        return out


# ------------------------------------------------------------------- checks
def crs_check(crs_valid: bool, is_geographic: bool, extent: Optional[Sequence[float]],
              authid: str = "", spatial: bool = True) -> Tuple[str, str]:
    """Judge a layer CRS against its extent ``(xmin, ymin, xmax, ymax)``.

    Returns ``(status, message)``."""
    if not spatial:
        return INFO, "Table without geometry - no CRS needed."
    if not crs_valid:
        return ERROR, "No CRS set. Set it in Layer Properties > Source."
    name = authid or "custom CRS"
    if not extent or any(v is None for v in extent):
        return OK, f"{name} (empty layer)"
    xmin, ymin, xmax, ymax = extent
    looks_degrees = -180.5 <= xmin <= xmax <= 180.5 and -90.5 <= ymin <= ymax <= 90.5
    if is_geographic:
        if not looks_degrees:
            return ERROR, (f"{name} is in degrees but coordinates reach "
                           f"{max(abs(xmin), abs(xmax), abs(ymin), abs(ymax)):,.0f}. "
                           "The data is probably projected (meters); the CRS is wrong.")
        return OK, f"{name} (geographic, degrees)"
    width, height = xmax - xmin, ymax - ymin
    if looks_degrees and (width or height) and width < 360 and height < 180 \
            and max(abs(xmin), abs(xmax)) > 0.001:
        return WARN, (f"{name} is projected, but all coordinates are within "
                      "±180/±90. The data may be in degrees (e.g. EPSG:4326).")
    return OK, f"{name} (projected)"


def all_null_fields(field_names: Sequence[str], null_counts: Dict[str, int],
                    feature_count: int) -> List[str]:
    """Fields whose every value is NULL (empty strings count as NULL)."""
    if feature_count <= 0:
        return []
    return [n for n in field_names if null_counts.get(n, 0) >= feature_count]


def duplicate_groups(keys: Dict[int, object]) -> List[List[int]]:
    """Group feature ids sharing the same key; only groups of 2+ returned."""
    groups: Dict[object, List[int]] = {}
    for fid, key in keys.items():
        if key is None:
            continue
        groups.setdefault(key, []).append(fid)
    return [sorted(g) for g in groups.values() if len(g) > 1]


def extra_fids(groups: List[List[int]]) -> List[int]:
    """All ids of each duplicate group except the first one (the keeper)."""
    return sorted(f for g in groups for f in g[1:])


def multipart_status(n_single: int, n_multi: int, layer_is_multi: bool) -> Tuple[str, str]:
    if n_single and n_multi:
        return WARN, f"{n_single:,} single-part and {n_multi:,} multi-part features"
    if n_multi:
        return OK, "All features are multi-part"
    if n_single:
        if layer_is_multi:
            return OK, "Layer type is multi, all features have one part"
        return OK, "All features are single-part"
    return OK, "No geometries"


def build_report(layer_name: str, feature_count: int, stats: dict) -> HealthReport:
    """Turn raw scan statistics into report rows.

    ``stats`` keys: invalid (list of (fid, reason)), empty (fids),
    dup_geom_groups, dup_key_groups (or None), key_field, single, multi,
    layer_is_multi, crs (status, message), null_fields (names), spatial,
    z_m (text)."""
    rep = HealthReport(layer_name, feature_count)
    spatial = stats.get("spatial", True)
    if spatial:
        inv = stats.get("invalid", [])
        reasons = {}
        for _fid, why in inv:
            reasons[why] = reasons.get(why, 0) + 1
        top = ", ".join(f"{w} ({n})" for w, n in sorted(reasons.items(),
                                                       key=lambda kv: -kv[1])[:3])
        rep.rows.append(CheckRow(INVALID, len(inv), ERROR if inv else OK,
                                 top or "All geometries are valid",
                                 [f for f, _w in inv], "Fix" if inv else ""))
        emp = stats.get("empty", [])
        rep.rows.append(CheckRow(EMPTY, len(emp), WARN if emp else OK,
                                 "Features without geometry" if emp else "None",
                                 list(emp), "Remove" if emp else ""))
        dg = stats.get("dup_geom_groups", [])
        dfid = extra_fids(dg)
        rep.rows.append(CheckRow(DUP_GEOM, len(dfid), WARN if dfid else OK,
                                 f"{len(dg)} group(s), {len(dfid)} extra copies" if dg
                                 else "None", dfid, "Remove" if dfid else ""))
        st, msg = multipart_status(stats.get("single", 0), stats.get("multi", 0),
                                   stats.get("layer_is_multi", False))
        if stats.get("z_m"):
            msg += f" · {stats['z_m']}"
        rep.rows.append(CheckRow(MULTIPART, None, st, msg, [],
                                 "Make multi" if st == WARN else ""))
    st, msg = stats.get("crs", (INFO, ""))
    rep.rows.append(CheckRow(CRS, None, st, msg))
    kg = stats.get("dup_key_groups")
    if kg is not None:
        kfid = sorted(f for g in kg for f in g)
        rep.rows.append(CheckRow(DUP_KEY, len(kfid), WARN if kg else OK,
                                 f"{len(kg)} value(s) used more than once in "
                                 f"'{stats.get('key_field', '')}'" if kg else
                                 f"All '{stats.get('key_field', '')}' values are unique",
                                 kfid, "Select" if kg else ""))
    nf = stats.get("null_fields", [])
    rep.rows.append(CheckRow(NULL_FIELDS, len(nf), WARN if nf else OK,
                             ", ".join(nf[:8]) + (" ..." if len(nf) > 8 else "") if nf
                             else "Every field has data", [],
                             "Drop" if nf else "", list(nf)))
    return rep
