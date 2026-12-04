"""Output-path helpers (pure Python, unit-testable)."""

import os
from typing import Optional

DRIVERS = {
    ".gpkg": "GPKG",
    ".shp": "ESRI Shapefile",
    ".geojson": "GeoJSON",
}

FILE_FILTER = ("GeoPackage (*.gpkg);;ESRI Shapefile (*.shp);;GeoJSON (*.geojson)")

SHP_SIDECARS = (".shx", ".dbf", ".prj", ".cpg", ".qpj", ".sbn", ".sbx", ".qix")


def driver_for_path(path: str) -> Optional[str]:
    return DRIVERS.get(os.path.splitext(path or "")[1].lower())


def ensure_extension(path: str, selected_filter: str = "") -> str:
    """Append an extension derived from the file-dialog filter if missing."""
    if not path:
        return path
    if driver_for_path(path):
        return path
    f = (selected_filter or "").lower()
    if "shp" in f:
        return path + ".shp"
    if "geojson" in f:
        return path + ".geojson"
    return path + ".gpkg"


def is_file_locked(path: str) -> bool:
    """Best-effort lock check: tries to open an existing file for append."""
    if not os.path.exists(path):
        return False
    try:
        with open(path, "a+b"):
            pass
        return False
    except OSError:
        return True


def validate_output_path(path: str, open_sources: Optional[list] = None) -> Optional[str]:
    """Return an error message or None if ``path`` is usable for writing.

    ``open_sources`` - list of file paths currently loaded in the QGIS project;
    overwriting those would fail or corrupt the open layer.
    """
    if not path or not path.strip():
        return "Output path is empty."
    path = path.strip()
    if not driver_for_path(path):
        return "Output must end with .gpkg, .shp or .geojson."
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        return f"Output folder does not exist: {folder}"
    if not os.access(folder, os.W_OK):
        return f"Output folder is not writable: {folder}"
    norm = os.path.normcase(os.path.abspath(path))
    for src in open_sources or []:
        if os.path.normcase(os.path.abspath(src)) == norm:
            return ("Output file is currently loaded in the QGIS project. "
                    "Remove that layer or choose another file name.")
    candidates = [path]
    if path.lower().endswith(".shp"):
        base = os.path.splitext(path)[0]
        candidates += [base + ext for ext in SHP_SIDECARS]
    for c in candidates:
        if is_file_locked(c):
            return f"File is locked by another program: {c}"
    return None


def source_file_path(source: str) -> str:
    """Strip provider options ("file.gpkg|layername=x") from a layer source."""
    return (source or "").split("|")[0].split("?")[0]
