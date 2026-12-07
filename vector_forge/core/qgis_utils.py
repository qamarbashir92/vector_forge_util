"""Small QGIS helpers that smooth over QGIS 3 (Qt5) / QGIS 4 (Qt6) differences."""

import traceback

from qgis.core import (
    Qgis,
    QgsFeatureRequest,
    QgsMessageLog,
    QgsProject,
    QgsVectorLayer,
)

from .paths import source_file_path


def enum_value(v) -> int:
    """int() for both PyQt5 ints and PyQt6 Enum members."""
    try:
        return int(v)
    except TypeError:
        return int(v.value)


def field_definitions(layer: QgsVectorLayer) -> dict:
    """Plain-dict field definitions keyed by name (input for core.mapper)."""
    defs = {}
    for f in layer.fields():
        try:
            sub = enum_value(f.subType())
        except Exception:  # noqa: BLE001 - very old QGIS
            sub = 0
        defs[f.name()] = {
            "name": f.name(),
            "type": enum_value(f.type()),
            "type_name": f.typeName(),
            "length": f.length(),
            "precision": f.precision(),
            "sub_type": sub,
        }
    return defs


def project_vector_layers():
    """All valid vector layers in the current project, in layer-tree order."""
    project = QgsProject.instance()
    root = project.layerTreeRoot()
    ordered = []
    seen = set()
    for node in root.findLayers():
        lyr = node.layer()
        if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.id() not in seen:
            ordered.append(lyr)
            seen.add(lyr.id())
    # Layers not in the tree (rare) still count.
    for lyr in project.mapLayers().values():
        if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.id() not in seen:
            ordered.append(lyr)
            seen.add(lyr.id())
    return ordered


def open_file_sources():
    """File paths of all project layers (used to avoid overwriting open files)."""
    out = []
    for lyr in QgsProject.instance().mapLayers().values():
        p = source_file_path(lyr.source())
        if p:
            out.append(p)
    return out


def is_spatial(layer: QgsVectorLayer) -> bool:
    return layer.isSpatial()


def geometry_type_name(layer: QgsVectorLayer) -> str:
    try:
        from qgis.core import QgsWkbTypes
        return QgsWkbTypes.geometryDisplayString(layer.geometryType())
    except Exception:  # noqa: BLE001
        return str(layer.geometryType())


def is_polygon_layer(layer: QgsVectorLayer) -> bool:
    gt = layer.geometryType()
    poly = getattr(getattr(Qgis, "GeometryType", None), "Polygon", None)
    if poly is None:
        from qgis.core import QgsWkbTypes
        poly = QgsWkbTypes.PolygonGeometry
    return gt == poly


def no_geometry_check_value():
    """Value for QgsProcessingContext.setInvalidGeometryCheck(): skip checks."""
    enum = getattr(Qgis, "InvalidGeometryCheck", None)
    if enum is not None:
        return enum.NoCheck
    return QgsFeatureRequest.GeometryNoCheck


def message_level(name: str):
    """Qgis.MessageLevel member by name ('Info', 'Warning', 'Critical', 'Success')."""
    enum = getattr(Qgis, "MessageLevel", None)
    if enum is not None and hasattr(enum, name):
        return getattr(enum, name)
    return getattr(Qgis, name)


def log_ignored_error(context: str) -> None:
    """Record a non-fatal error in the QGIS log panel (VectorForge tab).

    Call from an ``except`` block whose error should not stop the user's work.
    """
    try:
        QgsMessageLog.logMessage(
            f"{context}\n{traceback.format_exc()}", "VectorForge",
            message_level("Info"))
    except Exception:  # noqa: BLE001 - logging must never raise
        return


def _alg_flag(name: str):
    """Processing algorithm flag across QGIS versions (e.g. 'HideFromToolbox')."""
    enum = getattr(Qgis, "ProcessingAlgorithmFlag", None)
    if enum is not None and hasattr(enum, name):
        return getattr(enum, name)
    from qgis.core import QgsProcessingAlgorithm
    return getattr(QgsProcessingAlgorithm, "Flag" + name)


def _enum_int(value):
    """int() of a Qt5 int enum or a Qt6 Python enum."""
    try:
        return int(value)
    except TypeError:
        return int(getattr(value, "value", -2))


def _param_signature(alg):
    """``(type_name, layer_type)`` per parameter, for ``transforms.is_vector_tool``."""
    sig = []
    for p in alg.parameterDefinitions():
        layer_type = None
        if p.type() == "multilayer" and hasattr(p, "layerType"):
            try:
                layer_type = _enum_int(p.layerType())
            except Exception:  # noqa: BLE001
                layer_type = None
        sig.append((p.type(), layer_type))
    return sig


def toolbox_entries(vector_only: bool = True):
    """Processing Toolbox algorithms as ``transforms.ToolEntry`` objects
    (hidden and deprecated algorithms are skipped). With ``vector_only``
    only tools that work on vector data are returned."""
    from qgis.core import QgsApplication

    from .transforms import ToolEntry, is_vector_tool

    hidden = _alg_flag("HideFromToolbox")
    deprecated = _alg_flag("Deprecated")
    out = []
    for alg in QgsApplication.processingRegistry().algorithms():
        flags = alg.flags()
        if flags & hidden or flags & deprecated:
            continue
        if vector_only and not is_vector_tool(_param_signature(alg)):
            continue
        prov = alg.provider()
        out.append(ToolEntry(
            alg_id=alg.id(),
            name=alg.displayName(),
            group=alg.group(),
            provider=prov.name() if prov is not None else "",
            tags=tuple(alg.tags()),
        ))
    return out
