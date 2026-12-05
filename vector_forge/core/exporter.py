"""Batch Export / Split by Attribute planning (pure Python, unit-testable).

The planners decide *where* each output goes; ``processor`` turns the plan
into Processing steps.
"""

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .paths import safe_file_name, unique_path


@dataclass(frozen=True)
class Format:
    label: str
    ext: str
    driver: str
    multi_layer: bool = False      # can hold several layers in one file
    layer_options: tuple = ()      # OGR layer creation options


FORMATS: Dict[str, Format] = {f.label: f for f in (
    Format("GeoPackage", ".gpkg", "GPKG", True),
    Format("ESRI Shapefile", ".shp", "ESRI Shapefile"),
    Format("GeoJSON", ".geojson", "GeoJSON"),
    Format("FlatGeobuf", ".fgb", "FlatGeobuf"),
    Format("KML", ".kml", "KML"),
    Format("CSV (geometry as WKT)", ".csv", "CSV", False, ("GEOMETRY=AS_WKT",)),
    Format("CSV (attributes only)", ".csv", "CSV"),
    Format("GML", ".gml", "GML"),
    Format("Excel (XLSX)", ".xlsx", "XLSX"),
)}
DEFAULT_FORMAT = "GeoPackage"

ALL_DRIVERS = {f.ext: f.driver for f in FORMATS.values()}


def format_by_label(label: str) -> Format:
    return FORMATS.get(label, FORMATS[DEFAULT_FORMAT])


@dataclass
class ExportTarget:
    layer_id: str
    layer_name: str
    path: str                 # file to write
    table: str = ""           # layer/table name inside a multi-layer file


def plan_batch(layers: Sequence[tuple], fmt: Format, folder: str = "",
               single_file: str = "", pattern: str = "{layer}") -> List[ExportTarget]:
    """``layers`` = [(layer_id, layer_name)].

    * ``single_file`` set (and format multi-layer) → every layer is a table
      in that one file.
    * otherwise one file per layer in ``folder`` named by ``pattern``.
    """
    targets: List[ExportTarget] = []
    if single_file:
        tables = set()
        for lid, name in layers:
            t = unique_path(safe_file_name(name), tables)
            targets.append(ExportTarget(lid, name, single_file, t))
        return targets
    taken: set = set()
    for lid, name in layers:
        stem = safe_file_name(apply_pattern(pattern, layer=name))
        path = unique_path(os.path.join(folder, stem + fmt.ext), taken)
        targets.append(ExportTarget(lid, name, path,
                                    os.path.splitext(os.path.basename(path))[0]))
    return targets


def apply_pattern(pattern: str, **values) -> str:
    """Fill ``{layer}``, ``{value}``, ``{field}``, ``{n}`` in a name pattern.
    Unknown placeholders are left as text instead of raising."""
    out = pattern or "{layer}"
    for k, v in values.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def plan_split(values: Sequence, fmt: Format, folder: str, layer_name: str,
               field_name: str, pattern: str = "{layer}_{value}") -> List[tuple]:
    """``(value, path)`` for every value; NULL becomes ``NULL`` in names."""
    taken: set = set()
    out = []
    for i, v in enumerate(values, 1):
        text = "NULL" if v is None else str(v)
        stem = safe_file_name(apply_pattern(pattern, layer=layer_name, value=text,
                                            field=field_name, n=i), fallback=f"part_{i}")
        out.append((v, unique_path(os.path.join(folder, stem + fmt.ext), taken)))
    return out


def ogr_table_uri(path: str, table: str) -> str:
    """Processing sink destination writing ``table`` into an existing or new
    multi-layer file (GeoPackage)."""
    t = table.replace('"', "")
    p = path.replace("'", "''")
    return f"ogr:dbname='{p}' table=\"{t}\" (geom)"


def validate_batch(folder: str, single_file: str, fmt: Format,
                   n_layers: int) -> Optional[str]:
    if n_layers == 0:
        return "Tick at least one layer."
    if single_file:
        if not fmt.multi_layer:
            return f"{fmt.label} cannot hold several layers in one file."
        if os.path.splitext(single_file)[1].lower() != fmt.ext:
            return f"Output file must end with {fmt.ext}."
        d = os.path.dirname(os.path.abspath(single_file))
        if not os.path.isdir(d):
            return f"Folder does not exist: {d}"
        return None
    if not folder:
        return "Choose an output folder."
    if not os.path.isdir(folder):
        return f"Folder does not exist: {folder}"
    if not os.access(folder, os.W_OK):
        return f"Folder is not writable: {folder}"
    return None


def existing_outputs(paths: Sequence[str]) -> List[str]:
    return sorted({p for p in paths if os.path.exists(p)})
