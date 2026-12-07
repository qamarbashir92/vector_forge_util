"""Background read jobs for the VectorForge tools (need QGIS).

Every ``*_job`` function runs on the main thread, snapshots what it needs
(a ``QgsVectorLayerFeatureSource``, field names, CRS info) and returns a
callable ``fn(task)`` for ``worker.CallableTask``. The callable only reads
the snapshot, so it is safe in a background thread. Results are plain Python
objects; the UI applies any change on the main thread.
"""

import hashlib
import math
import re
from collections import Counter
from typing import Dict, List, Optional, Sequence

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsFeatureRequest,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
    QgsWkbTypes,
)

from . import attrs as attr_ops
from . import diff as diffmod
from . import dupes as dupemod
from . import health
from .processor import _flag

PROGRESS_EVERY = 500


# ------------------------------------------------------------------ helpers
def is_null(v) -> bool:
    if v is None:
        return True
    try:
        return bool(v.isNull())
    except AttributeError:
        return False


def py_value(v):
    """QVariant NULL → None; other values unchanged."""
    return None if is_null(v) else v


def _request(fids: Optional[Sequence[int]] = None, geometry: bool = True,
             attrs: Optional[Sequence[int]] = None) -> QgsFeatureRequest:
    req = QgsFeatureRequest()
    if fids is not None:
        req.setFilterFids(list(fids))
    if not geometry:
        req.setFlags(_flag("NoGeometry"))
    if attrs is not None:
        req.setSubsetOfAttributes(list(attrs))
    return req


class Snapshot:
    """Thread-safe copy of what a job needs from a layer."""

    def __init__(self, layer: QgsVectorLayer, selected_only: bool = False):
        self.source = QgsVectorLayerFeatureSource(layer)
        self.name = layer.name()
        self.fields = layer.fields()
        self.field_names = self.fields.names()
        self.spatial = layer.isSpatial()
        self.crs = QgsCoordinateReferenceSystem(layer.crs())
        self.wkb_type = layer.wkbType()
        self.geom_type = layer.geometryType()
        self.fids = list(layer.selectedFeatureIds()) if selected_only else None
        n = len(self.fids) if self.fids is not None else layer.featureCount()
        self.total = max(int(n), 1) if n is not None else 1

    def features(self, geometry=True, attrs=None):
        return self.source.getFeatures(_request(self.fids, geometry and self.spatial, attrs))

    def progress(self, task, i, start=0.0, span=100.0):
        if i % PROGRESS_EVERY == 0:
            task.setProgress(start + span * min(i / self.total, 1.0))
            return task.isCanceled()
        return False


def geom_hash(g: QgsGeometry, tolerance: float = 0.0) -> Optional[bytes]:
    """Order-independent fingerprint of a geometry (None for empty)."""
    if g is None or g.isNull() or g.isEmpty():
        return None
    gg = QgsGeometry(g)
    if tolerance > 0:
        snapped = gg.snappedToGrid(tolerance, tolerance)
        if snapped is not None and not snapped.isNull():
            gg = snapped
    try:
        gg.normalize()
    except AttributeError:  # very old QGIS
        pass
    # Fingerprint for duplicate detection only (not security): BLAKE2b is
    # faster than MD5 and is not flagged as a weak security hash.
    return hashlib.blake2b(bytes(gg.asWkb()), digest_size=16).digest()


def geom_size(g: QgsGeometry) -> float:
    if g is None or g.isNull():
        return 0.0
    gt = QgsWkbTypes.geometryType(g.wkbType())
    if gt == _poly_type():
        return g.area()
    if gt == _line_type():
        return g.length()
    return 0.0


def _gtype(name: str):
    from qgis.core import Qgis
    enum = getattr(Qgis, "GeometryType", None)
    if enum is not None:
        return getattr(enum, name)
    return getattr(QgsWkbTypes, {"Point": "PointGeometry", "Line": "LineGeometry",
                                 "Polygon": "PolygonGeometry"}[name])


def _poly_type():
    return _gtype("Polygon")


def _line_type():
    return _gtype("Line")


def _point_type():
    return _gtype("Point")


def geometry_kind(layer_or_type) -> str:
    gt = layer_or_type.geometryType() if hasattr(layer_or_type, "geometryType") \
        else layer_or_type
    if gt == _poly_type():
        return "polygon"
    if gt == _line_type():
        return "line"
    if gt == _point_type():
        return "point"
    return "none"


_REASON_CUT = re.compile(r"\s+(at|near|\[|\(|in ring)\b.*$", re.IGNORECASE)


def invalid_reason(g: QgsGeometry) -> str:
    try:
        from qgis.core import Qgis
        engine = getattr(getattr(Qgis, "GeometryValidationEngine", None), "Geos", None)
        errs = g.validateGeometry(engine) if engine is not None else g.validateGeometry()
    except Exception:  # noqa: BLE001
        errs = []
    if not errs:
        return "Invalid"
    text = errs[0].what() or "Invalid"
    return _REASON_CUT.sub("", text).strip() or "Invalid"


def make_field(name: str, type_id: int, length: int = 0, precision: int = 0) -> QgsField:
    """QgsField for QGIS 3 (QVariant.Type) and QGIS 4 (QMetaType.Type)."""
    try:
        from qgis.PyQt.QtCore import QMetaType
        return QgsField(name, QMetaType.Type(type_id), "", length, precision)
    except TypeError:
        from qgis.PyQt.QtCore import QVariant
        return QgsField(name, QVariant.Type(type_id), "", length, precision)


def _unit(enum_name: str, member: str, legacy: str):
    from qgis.core import Qgis, QgsUnitTypes
    enum = getattr(Qgis, enum_name, None)
    if enum is not None and hasattr(enum, member):
        return getattr(enum, member)
    return getattr(QgsUnitTypes, legacy)


def distance_area(crs, ellipsoidal: bool) -> QgsDistanceArea:
    da = QgsDistanceArea()
    proj = QgsProject.instance()
    da.setSourceCrs(crs, proj.transformContext())
    ell = proj.ellipsoid() if ellipsoidal else "NONE"
    if ellipsoidal and (not ell or ell == "NONE"):
        ell = "EPSG:7030"  # WGS 84 when the project has no ellipsoid
    da.setEllipsoid(ell)
    return da


# ------------------------------------------------------------- health check
def health_scan_job(layer: QgsVectorLayer, selected_only: bool = False,
                    key_field: str = "", checks: Optional[set] = None):
    snap = Snapshot(layer, selected_only)
    checks = checks if checks is not None else {
        health.INVALID, health.EMPTY, health.DUP_GEOM, health.MULTIPART,
        health.CRS, health.NULL_FIELDS, health.DUP_KEY}
    crs = layer.crs()
    crs_info = (crs.isValid(), crs.isGeographic(), crs.authid())
    layer_multi = QgsWkbTypes.isMultiType(layer.wkbType())
    zm = []
    if QgsWkbTypes.hasZ(layer.wkbType()):
        zm.append("has Z")
    if QgsWkbTypes.hasM(layer.wkbType()):
        zm.append("has M")
    key_idx = snap.fields.indexOf(key_field) if key_field else -1
    want_geom = snap.spatial and bool(checks & {health.INVALID, health.EMPTY,
                                                health.DUP_GEOM, health.MULTIPART,
                                                health.CRS})

    def _run(task):
        invalid, empty = [], []
        ghash: Dict[int, object] = {}
        keys: Dict[int, object] = {}
        nulls = Counter()
        single = multi = many_parts = 0
        ext = None
        n = 0
        names = snap.field_names
        for f in snap.features(geometry=want_geom):
            n += 1
            fid = f.id()
            if want_geom:
                g = f.geometry()
                if g is None or g.isNull() or g.isEmpty():
                    empty.append(fid)
                else:
                    if health.INVALID in checks and not g.isGeosValid():
                        invalid.append((fid, invalid_reason(g)))
                    if health.DUP_GEOM in checks:
                        ghash[fid] = geom_hash(g)
                    if QgsWkbTypes.isMultiType(g.wkbType()):
                        multi += 1
                    else:
                        single += 1
                    if g.constGet().partCount() > 1:
                        many_parts += 1
                    bb = g.boundingBox()
                    if ext is None:
                        ext = QgsRectangle(bb)
                    else:
                        ext.combineExtentWith(bb)
            if health.NULL_FIELDS in checks or key_idx >= 0:
                vals = f.attributes()
                if health.NULL_FIELDS in checks:
                    for i, v in enumerate(vals):
                        if is_null(v) or (isinstance(v, str) and not v.strip()):
                            nulls[names[i]] += 1
                if key_idx >= 0:
                    kv = py_value(vals[key_idx])
                    keys[fid] = None if kv is None else (str(kv).strip().lower()
                                                         if isinstance(kv, str) else kv)
            if snap.progress(task, n):
                return None
        if many_parts:
            zm.insert(0, f"{many_parts:,} feature(s) with 2+ parts")
        stats = {
            "spatial": snap.spatial and want_geom,
            "invalid": invalid if health.INVALID in checks else [],
            "empty": empty if health.EMPTY in checks else [],
            "dup_geom_groups": health.duplicate_groups(ghash),
            "single": single if health.MULTIPART in checks else 0,
            "multi": multi if health.MULTIPART in checks else 0,
            "layer_is_multi": layer_multi,
            "z_m": ", ".join(zm),
            "null_fields": health.all_null_fields(names, nulls, n)
            if health.NULL_FIELDS in checks else [],
        }
        if health.CRS in checks:
            extent = None if ext is None else (ext.xMinimum(), ext.yMinimum(),
                                               ext.xMaximum(), ext.yMaximum())
            stats["crs"] = health.crs_check(crs_info[0], crs_info[1], extent, crs_info[2],
                                            snap.spatial)
        else:
            stats["crs"] = (health.INFO, "Not checked")
        if key_idx >= 0:
            stats["dup_key_groups"] = health.duplicate_groups(keys)
            stats["key_field"] = key_field
        return health.build_report(snap.name, n, stats)

    return _run


# ------------------------------------------------------------ unique values
def unique_values_job(layer: QgsVectorLayer, field_name: str, selected_only=False):
    snap = Snapshot(layer, selected_only)
    idx = snap.fields.indexOf(field_name)

    def _run(task):
        c = Counter()
        for i, f in enumerate(snap.features(geometry=False, attrs=[idx]), 1):
            c[py_value(f.attributes()[idx])] += 1
            if snap.progress(task, i):
                return None
        return c

    return _run


def field_values_job(layer: QgsVectorLayer, field_names: Sequence[str],
                     selected_only=False):
    """Values of several fields: {"rows": [tuple...], "count": n}."""
    snap = Snapshot(layer, selected_only)
    idxs = [snap.fields.indexOf(n) for n in field_names]

    def _run(task):
        rows = []
        for i, f in enumerate(snap.features(geometry=False, attrs=idxs), 1):
            a = f.attributes()
            rows.append(tuple(py_value(a[j]) for j in idxs))
            if snap.progress(task, i):
                return None
        return rows

    return _run


def join_keys_job(layer, layer_field, table, table_field, selected_only=False):
    a = field_values_job(layer, [layer_field], selected_only)
    b = field_values_job(table, [table_field], False)

    def _run(task):
        ra = a(task)
        if ra is None:
            return None
        rb = b(task)
        if rb is None:
            return None
        return [r[0] for r in ra], [r[0] for r in rb]

    return _run


# --------------------------------------------------------------- duplicates
def duplicates_job(layer: QgsVectorLayer, fields: Sequence[str], geom_mode: str = "none",
                   tolerance: float = 0.0, selected_only=False, ignore_case=True):
    """geom_mode: none / exact / tolerance."""
    snap = Snapshot(layer, selected_only)
    idxs = [snap.fields.indexOf(n) for n in fields]
    use_geom = snap.spatial and geom_mode != "none"

    def _run(task):
        keys, sizes, filled = {}, {}, {}
        for i, f in enumerate(snap.features(geometry=use_geom), 1):
            a = f.attributes()
            parts = []
            if idxs:
                parts.append(dupemod.attr_key([a[j] for j in idxs], ignore_case))
            if use_geom:
                g = f.geometry()
                h = geom_hash(g, tolerance if geom_mode == "tolerance" else 0.0)
                if h is None:
                    keys[f.id()] = None
                    continue
                parts.append(h)
                sizes[f.id()] = geom_size(g)
            keys[f.id()] = tuple(parts) if parts else None
            filled[f.id()] = sum(1 for v in a if not is_null(v) and v != "")
            if snap.progress(task, i):
                return None
        return {"groups": dupemod.group(keys), "sizes": sizes, "filled": filled}

    return _run


# ------------------------------------------------------------------ compare
def compare_job(old: QgsVectorLayer, new: QgsVectorLayer, id_field: str,
                compare_geom=True, tolerance=0.0, fields: Sequence[str] = ()):
    so, sn = Snapshot(old), Snapshot(new)
    io, inew = so.fields.indexOf(id_field), sn.fields.indexOf(id_field)
    xform = None
    if compare_geom and so.spatial and sn.spatial and so.crs != sn.crs \
            and so.crs.isValid() and sn.crs.isValid():
        xform = QgsCoordinateTransform(sn.crs, so.crs, QgsProject.instance())
    fo = [so.field_names.index(f) for f in fields]
    fn = [sn.field_names.index(f) for f in fields]
    use_geom = compare_geom and so.spatial and sn.spatial
    kind = geometry_kind(so.geom_type)

    def _read(snap, key_idx, fidx, transform, start, task):
        data, geoms, ids = {}, {}, []
        for i, f in enumerate(snap.features(geometry=use_geom or snap.spatial), 1):
            a = f.attributes()
            key = py_value(a[key_idx])
            if isinstance(key, float) and key.is_integer():
                key = int(key)
            ids.append(key)
            data[key] = {"fid": f.id(),
                         "attrs": {fields[k]: py_value(a[j]) for k, j in enumerate(fidx)}}
            if snap.spatial:
                g = QgsGeometry(f.geometry())
                if transform is not None and not g.isNull():
                    g.transform(transform)
                geoms[key] = g
            if snap.progress(task, i, start, 45):
                return None
        return data, geoms, ids

    def _run(task):
        r_old = _read(so, io, fo, None, 0, task)
        if r_old is None:
            return None
        r_new = _read(sn, inew, fn, xform, 45, task)
        if r_new is None:
            return None
        (od, og, oids), (nd, ng, nids) = r_old, r_new
        gchanged = {}
        if use_geom:
            for k in od:
                if k not in nd:
                    continue
                a, b = og.get(k), ng.get(k)
                an = a is None or a.isNull() or a.isEmpty()
                bn = b is None or b.isNull() or b.isEmpty()
                if an and bn:
                    continue
                if an != bn:
                    gchanged[k] = (True, "added" if an else "removed")
                    continue
                if a.isGeosEqual(b):
                    continue
                h = a.hausdorffDistance(b)
                if h <= tolerance:
                    continue
                note = f"shift up to {h:.3g}"
                if kind == "polygon":
                    note += f", area {b.area() - a.area():+.3g}"
                elif kind == "line":
                    note += f", length {b.length() - a.length():+.3g}"
                gchanged[k] = (True, note)
        changes = diffmod.diff(od, nd, list(fields), gchanged)
        task.setProgress(100)
        return {"changes": changes, "old_geoms": og, "new_geoms": ng,
                "dup_old": diffmod.duplicate_ids(oids), "dup_new": diffmod.duplicate_ids(nids)}

    return _run


# ----------------------------------------------------------------- topology
def topology_job(layer: QgsVectorLayer, checks: set, tolerance: float = 0.0,
                 max_gap_area: float = 0.0, search_distance: float = 0.0,
                 selected_only=False):
    """checks ⊂ {"overlaps", "gaps", "dangles"}. Returns a list of
    ``(error_type, fids, QgsGeometry, note)``."""
    snap = Snapshot(layer, selected_only)
    kind = geometry_kind(layer)

    def _run(task):
        geoms = {}
        index = QgsSpatialIndex()
        for i, f in enumerate(snap.features(), 1):
            g = f.geometry()
            if g is None or g.isNull() or g.isEmpty():
                continue
            geoms[f.id()] = QgsGeometry(g)
            index.addFeature(f)
            if snap.progress(task, i, 0, 30):
                return None
        errors = []
        if kind == "polygon" and "overlaps" in checks:
            done = 0
            for fid, g in geoms.items():
                eng = QgsGeometry.createGeometryEngine(g.constGet())
                eng.prepareGeometry()
                for cid in index.intersects(g.boundingBox()):
                    if cid <= fid:
                        continue
                    other = geoms.get(cid)
                    if other is None or not eng.intersects(other.constGet()):
                        continue
                    inter = g.intersection(other)
                    if inter is None or inter.isEmpty():
                        continue
                    area = inter.area()
                    if area > max(tolerance, 0.0) and area > 0:
                        errors.append(("overlap", [fid, cid], inter,
                                       f"{area:.4g} sq units"))
                done += 1
                if done % 200 == 0:
                    task.setProgress(30 + 35 * done / max(len(geoms), 1))
                    if task.isCanceled():
                        return None
        if kind == "polygon" and "gaps" in checks and geoms:
            union = QgsGeometry.unaryUnion(list(geoms.values()))
            parts = union.asMultiPolygon() if union.isMultipart() else [union.asPolygon()]
            for poly in parts:
                for ring in poly[1:]:
                    hole = QgsGeometry.fromPolygonXY([ring])
                    a = hole.area()
                    if a <= tolerance:
                        continue
                    if max_gap_area > 0 and a > max_gap_area:
                        continue
                    near = [c for c in index.intersects(hole.boundingBox())]
                    errors.append(("gap", near[:20], hole, f"{a:.4g} sq units"))
            task.setProgress(80)
        if kind == "line" and "dangles" in checks:
            tol = max(tolerance, 0.0)
            done = 0
            for fid, g in geoms.items():
                lines = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
                for line in lines:
                    if len(line) < 2:
                        continue
                    ends = [line[0], line[-1]]
                    if ends[0] == ends[1]:
                        continue  # closed ring
                    for pt in ends:
                        pg = QgsGeometry.fromPointXY(QgsPointXY(pt))
                        box = pg.boundingBox().buffered(max(tol, search_distance) or 1e-9)
                        connected = False
                        nearest = None
                        for cid in index.intersects(box):
                            other = geoms.get(cid)
                            if other is None:
                                continue
                            if cid == fid:
                                # touching itself somewhere other than this end?
                                others = [ln for ln in lines if ln is not line]
                                for ln in others:
                                    if QgsGeometry.fromPolylineXY(ln).distance(pg) <= tol:
                                        connected = True
                                other_end = ends[1] if pt == ends[0] else ends[0]
                                if QgsGeometry.fromPointXY(QgsPointXY(other_end)) \
                                        .distance(pg) <= tol and other_end != pt:
                                    connected = True
                                continue
                            d = other.distance(pg)
                            if d <= tol:
                                connected = True
                                break
                            nearest = d if nearest is None else min(nearest, d)
                        if connected:
                            continue
                        if nearest is not None and search_distance > 0 \
                                and nearest <= search_distance:
                            errors.append(("undershoot", [fid], pg,
                                           f"{nearest:.4g} units from a line"))
                        else:
                            errors.append(("dangle", [fid], pg, "free end"))
                done += 1
                if done % 200 == 0:
                    task.setProgress(30 + 65 * done / max(len(geoms), 1))
                    if task.isCanceled():
                        return None
        task.setProgress(100)
        return errors

    return _run


# ----------------------------------------------------------------- simplify
def simplify_preview_job(layer: QgsVectorLayer, tolerance: float, method: int,
                         selected_only=False, sample: int = 3000):
    """method 0 = Douglas-Peucker, 1 = snap to grid, 2 = Visvalingam."""
    snap = Snapshot(layer, selected_only)
    kind = geometry_kind(layer)

    def _simplify(g):
        if method == 1:
            return g.snappedToGrid(tolerance, tolerance)
        if method == 2:
            from qgis.core import QgsMapToPixelSimplifier
            flag = getattr(QgsMapToPixelSimplifier, "SimplifyGeometry", 1)
            algo = getattr(QgsMapToPixelSimplifier, "Visvalingam", 2)
            return QgsMapToPixelSimplifier(flag, tolerance, algo).simplify(g)
        return g.simplify(tolerance)

    def _run(task):
        before = after = 0
        m0 = m1 = 0.0
        broken = n = 0
        for f in snap.features():
            g = f.geometry()
            if g is None or g.isNull() or g.isEmpty():
                continue
            n += 1
            s = _simplify(g)
            before += _vertices(g)
            if s is None or s.isNull() or s.isEmpty():
                broken += 1
            else:
                after += _vertices(s)
                m1 += s.area() if kind == "polygon" else s.length()
            m0 += g.area() if kind == "polygon" else g.length()
            if n >= sample:
                break
            if n % 200 == 0 and task.isCanceled():
                return None
        return {"sampled": n, "before": before, "after": after, "measure_before": m0,
                "measure_after": m1, "collapsed": broken, "kind": kind,
                "total": snap.total}

    return _run


def _vertices(g: QgsGeometry) -> int:
    try:
        return g.constGet().nCoordinates()
    except AttributeError:
        return sum(1 for _ in g.vertices())


# ------------------------------------------------------- attribute editing
def value_changes_job(layer: QgsVectorLayer, ops: Sequence[dict],
                      selected_only=False):
    """Compute ``{fid: {field_index: value}}`` for the queued value ops.
    All target fields must already exist on ``layer``."""
    snap = Snapshot(layer, selected_only)
    fields = snap.field_names
    need_geom = any(o["op"] in (attr_ops.MEASURE, attr_ops.XY) for o in ops)
    da_cache = {}
    for o in ops:
        if o["op"] == attr_ops.MEASURE:
            key = o.get("method", "ellipsoid") == "ellipsoid"
            if key not in da_cache:
                da_cache[key] = distance_area(snap.crs, key)
    to_wgs = None
    if any(o["op"] == attr_ops.XY and o.get("wgs84") for o in ops) and snap.crs.isValid():
        to_wgs = QgsCoordinateTransform(snap.crs, QgsCoordinateReferenceSystem("EPSG:4326"),
                                        QgsProject.instance())
    sq_m = _unit("AreaUnit", "SquareMeters", "AreaSquareMeters")
    meters = _unit("DistanceUnit", "Meters", "DistanceMeters")

    def _run(task):
        changes: Dict[int, Dict[int, object]] = {}
        feats = sorted(snap.features(geometry=need_geom), key=lambda f: f.id())
        counters = {}
        for n, f in enumerate(feats, 1):
            cur = {name: py_value(v) for name, v in zip(fields, f.attributes())}
            new = dict(cur)
            g = f.geometry() if need_geom else None
            for o in ops:
                kind = o["op"]
                if kind in attr_ops.TEXT_OPS:
                    new[o["field"]] = attr_ops.apply_value_op(new.get(o["field"]), o)
                elif kind == attr_ops.AUTO_ID:
                    i = counters.get(id(o), 0)
                    counters[id(o)] = i + 1
                    new[o["field"]] = int(o.get("start", 1)) + i * int(o.get("step", 1))
                elif kind == attr_ops.MEASURE:
                    if g is None or g.isNull() or g.isEmpty():
                        new[o["field"]] = None
                        continue
                    da = da_cache[o.get("method", "ellipsoid") == "ellipsoid"]
                    what = o.get("what", "area")
                    if what == "area":
                        v = da.convertAreaMeasurement(da.measureArea(g), sq_m)
                        val = attr_ops.convert_area(v, o["unit"])
                    elif what == "perimeter":
                        v = da.convertLengthMeasurement(da.measurePerimeter(g), meters)
                        val = attr_ops.convert_length(v, o["unit"])
                    else:
                        v = da.convertLengthMeasurement(da.measureLength(g), meters)
                        val = attr_ops.convert_length(v, o["unit"])
                    new[o["field"]] = None if math.isnan(val) else round(val, 6)
                elif kind == attr_ops.XY:
                    if g is None or g.isNull() or g.isEmpty():
                        new[o["x_field"]] = new[o["y_field"]] = None
                        continue
                    c = g.centroid()
                    if to_wgs is not None and o.get("wgs84"):
                        c = QgsGeometry(c)
                        c.transform(to_wgs)
                    p = c.asPoint()
                    nd = 8 if (o.get("wgs84") or snap.crs.isGeographic()) else 3
                    new[o["x_field"]] = round(p.x(), nd)
                    new[o["y_field"]] = round(p.y(), nd)
            diffs = {}
            for name, v in new.items():
                if v != cur.get(name) or (v is None) != (cur.get(name) is None):
                    diffs[fields.index(name)] = v
            if diffs:
                changes[f.id()] = diffs
            if snap.progress(task, n):
                return None
        return changes

    return _run


def add_missing_fields(layer: QgsVectorLayer, wanted: Sequence[tuple]) -> List[str]:
    """Add ``(name, type_key)`` fields via the provider (main thread)."""
    if not wanted:
        return []
    flds = [make_field(name, attr_ops.FIELD_TYPES[key][0],
                       20 if key == "Decimal" else 0, 6 if key == "Decimal" else 0)
            for name, key in wanted]
    if not layer.dataProvider().addAttributes(flds):
        raise RuntimeError(f"Could not add fields to '{layer.name()}'.")
    layer.updateFields()
    return [n for n, _k in wanted]


def apply_changes(layer: QgsVectorLayer, changes: Dict[int, Dict[int, object]]) -> int:
    if not changes:
        return 0
    if not layer.dataProvider().changeAttributeValues(changes):
        err = layer.dataProvider().lastError() if hasattr(layer.dataProvider(),
                                                          "lastError") else ""
        raise RuntimeError(f"Could not write values to '{layer.name()}'. {err}".strip())
    layer.reload()
    layer.triggerRepaint()
    return len(changes)
