"""Data-transformation operation table (pure Python, unit-testable).

Each operation maps to an existing QGIS Processing algorithm; VectorForge only
collects the inputs and either runs the tool or opens QGIS's own tool dialog
pre-filled with the same parameters.
"""

from typing import Any, Dict, List

OPERATIONS: Dict[str, Dict[str, Any]] = {
    "Reproject Layer": {
        "alg_id": "native:reprojectlayer",
        "help": "Reprojects a vector layer to a different CRS.",
    },
    "Buffer": {
        "alg_id": "native:buffer",
        "help": "Computes a buffer area for all features (distance in layer units).",
    },
    "Dissolve": {
        "alg_id": "native:dissolve",
        "help": "Merges features, optionally grouped by one or more fields.",
    },
    "Fix Geometries": {
        "alg_id": "native:fixgeometries",
        "help": "Attempts to create valid representations of invalid geometries.",
    },
    "Clip": {
        "alg_id": "native:clip",
        "help": "Clips the layer using the features of a polygon overlay layer.",
    },
}

OPERATION_NAMES = tuple(OPERATIONS.keys())


def alg_id_for(operation: str) -> str:
    try:
        return OPERATIONS[operation]["alg_id"]
    except KeyError:
        raise KeyError(f"Unknown operation '{operation}'") from None


def build_params(operation: str, input_layer: Any, output: str,
                 options: Dict[str, Any]) -> Dict[str, Any]:
    """Processing parameters for ``operation``.

    ``options`` keys per operation:
      Reproject Layer: target_crs
      Buffer:          distance, segments (5), dissolve (False)
      Dissolve:        fields (list[str])
      Clip:            overlay
    """
    p: Dict[str, Any] = {"INPUT": input_layer, "OUTPUT": output}
    if operation == "Reproject Layer":
        p["TARGET_CRS"] = options["target_crs"]
    elif operation == "Buffer":
        p.update({
            "DISTANCE": float(options.get("distance", 0)),
            "SEGMENTS": int(options.get("segments", 5)),
            "END_CAP_STYLE": int(options.get("end_cap", 0)),
            "JOIN_STYLE": int(options.get("join", 0)),
            "MITER_LIMIT": 2,
            "DISSOLVE": bool(options.get("dissolve", False)),
        })
    elif operation == "Dissolve":
        p["FIELD"] = list(options.get("fields") or [])
    elif operation == "Fix Geometries":
        pass
    elif operation == "Clip":
        p["OVERLAY"] = options["overlay"]
    else:
        raise KeyError(f"Unknown operation '{operation}'")
    return p


def validate_options(operation: str, options: Dict[str, Any],
                     available_fields: List[str] = ()) -> List[str]:
    """Return a list of problems with ``options`` (empty = OK)."""
    errs: List[str] = []
    if operation not in OPERATIONS:
        return [f"Unknown operation '{operation}'"]
    if operation == "Reproject Layer" and not options.get("target_crs"):
        errs.append("Choose a valid target CRS.")
    if operation == "Buffer":
        try:
            if float(options.get("distance", 0)) == 0:
                errs.append("Buffer distance must not be 0.")
        except (TypeError, ValueError):
            errs.append("Buffer distance must be a number.")
        if int(options.get("segments", 5)) < 1:
            errs.append("Segments must be at least 1.")
    if operation == "Dissolve":
        missing = [f for f in options.get("fields") or [] if f not in available_fields]
        if missing:
            errs.append("Dissolve field(s) not found: " + ", ".join(missing))
    if operation == "Clip" and options.get("overlay") is None:
        errs.append("Choose a polygon overlay layer for Clip.")
    return errs
