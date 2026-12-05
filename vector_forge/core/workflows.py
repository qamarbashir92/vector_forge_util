"""Saved Workflows: step catalogue, validation, (de)serialization (pure Python).

A workflow is an ordered list of steps ``{"type": ..., "params": {...}}``.
Every step reads the previous step's output; the last output is written to
the chosen folder. ``processor.workflow_steps`` turns it into Processing
steps.
"""

import json
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class StepType:
    key: str
    label: str
    alg_id: str
    # (param key, label, kind, default); kinds: crs, layer, number, text,
    # bool, fields, expression, json, alg
    options: Tuple[tuple, ...] = ()


STEP_TYPES: Dict[str, StepType] = {s.key: s for s in (
    StepType("fix", "Fix geometries", "native:fixgeometries"),
    StepType("reproject", "Reproject", "native:reprojectlayer",
             (("TARGET_CRS", "Target CRS", "crs", "EPSG:4326"),)),
    StepType("clip", "Clip by layer", "native:clip",
             (("OVERLAY", "Clip layer", "layer", ""),)),
    StepType("extract", "Filter by expression", "native:extractbyexpression",
             (("EXPRESSION", "Expression", "expression", ""),)),
    StepType("buffer", "Buffer", "native:buffer",
             (("DISTANCE", "Distance (layer units)", "number", 10.0),
              ("SEGMENTS", "Segments", "number", 8),
              ("DISSOLVE", "Dissolve result", "bool", False))),
    StepType("dissolve", "Dissolve", "native:dissolve",
             (("FIELD", "Dissolve fields (comma separated, empty = all)", "fields", ""),)),
    StepType("simplify", "Simplify", "native:simplifygeometries",
             (("TOLERANCE", "Tolerance (layer units)", "number", 1.0),)),
    StepType("single", "Multipart to single parts", "native:multiparttosingleparts"),
    StepType("multi", "Promote to multipart", "native:promotetomulti"),
    StepType("dedupe", "Delete duplicate geometries", "native:deleteduplicategeometries"),
    StepType("dropmz", "Drop Z / M values", "native:dropmzvalues",
             (("DROP_Z_VALUES", "Drop Z", "bool", True),
              ("DROP_M_VALUES", "Drop M", "bool", True))),
    StepType("delfields", "Delete fields", "native:deletecolumn",
             (("COLUMN", "Fields (comma separated)", "fields", ""),)),
    StepType("keepfields", "Keep only fields", "native:retainfields",
             (("FIELDS", "Fields (comma separated)", "fields", ""),)),
    StepType("calc", "Field calculator", "native:fieldcalculator",
             (("FIELD_NAME", "Field name", "text", "new_field"),
              ("FIELD_TYPE", "Type (0 decimal, 1 integer, 2 text, 3 date)", "number", 0),
              ("FORMULA", "Expression", "expression", ""))),
    StepType("custom", "Any Processing tool (advanced)", "",
             (("ALG_ID", "Algorithm id (e.g. native:centroids)", "alg", ""),
              ("PARAMS", "Extra parameters as JSON", "json", "{}"))),
)}

STEP_ORDER = tuple(STEP_TYPES)


def default_params(step_type: str) -> dict:
    st = STEP_TYPES[step_type]
    return {key: default for key, _label, _kind, default in st.options}


def new_step(step_type: str) -> dict:
    return {"type": step_type, "params": default_params(step_type)}


def split_fields(text) -> List[str]:
    if isinstance(text, (list, tuple)):
        return [str(t).strip() for t in text if str(t).strip()]
    return [t.strip() for t in str(text or "").split(",") if t.strip()]


def describe(step: dict) -> str:
    st = STEP_TYPES.get(step.get("type"))
    if st is None:
        return f"Unknown step {step.get('type')!r}"
    p = step.get("params", {})
    if st.key == "reproject":
        return f"Reproject → {p.get('TARGET_CRS')}"
    if st.key == "clip":
        return f"Clip by '{p.get('OVERLAY_NAME') or p.get('OVERLAY') or '?'}'"
    if st.key == "extract":
        return f"Filter: {p.get('EXPRESSION')}"
    if st.key == "buffer":
        return f"Buffer {p.get('DISTANCE')}" + (" (dissolved)" if p.get("DISSOLVE") else "")
    if st.key == "dissolve":
        f = split_fields(p.get("FIELD"))
        return "Dissolve" + (f" by {', '.join(f)}" if f else " (all)")
    if st.key == "simplify":
        return f"Simplify {p.get('TOLERANCE')}"
    if st.key in ("delfields", "keepfields"):
        key = "COLUMN" if st.key == "delfields" else "FIELDS"
        return f"{st.label}: {', '.join(split_fields(p.get(key)))}"
    if st.key == "calc":
        return f"Calculate '{p.get('FIELD_NAME')}' = {p.get('FORMULA')}"
    if st.key == "custom":
        return f"Tool {p.get('ALG_ID') or '?'}"
    return st.label


def validate_step(step: dict) -> Optional[str]:
    st = STEP_TYPES.get(step.get("type"))
    if st is None:
        return f"Unknown step type {step.get('type')!r}."
    p = step.get("params", {})
    for key, label, kind, _d in st.options:
        val = p.get(key)
        if kind in ("crs", "layer", "expression", "alg", "text") and not str(val or "").strip():
            return f"{st.label}: '{label}' is empty."
        if kind == "fields" and st.key in ("delfields", "keepfields") and not split_fields(val):
            return f"{st.label}: list at least one field."
        if kind == "number":
            try:
                float(val)
            except (TypeError, ValueError):
                return f"{st.label}: '{label}' must be a number."
        if kind == "json":
            try:
                if not isinstance(json.loads(val or "{}"), dict):
                    return f"{st.label}: parameters must be a JSON object."
            except ValueError as exc:
                return f"{st.label}: invalid JSON ({exc})."
    return None


def validate_workflow(steps: Sequence[dict]) -> List[str]:
    if not steps:
        return ["Add at least one step."]
    errs = []
    for i, s in enumerate(steps, 1):
        e = validate_step(s)
        if e:
            errs.append(f"Step {i}: {e}")
    return errs


def step_params(step: dict) -> dict:
    """Processing params for one step (without INPUT / OUTPUT)."""
    st = STEP_TYPES[step["type"]]
    p = dict(step.get("params", {}))
    out = {}
    if st.key == "custom":
        out.update(json.loads(p.get("PARAMS") or "{}"))
        return out
    for key, _label, kind, _d in st.options:
        val = p.get(key)
        if kind == "number":
            val = float(val)
            if key in ("SEGMENTS", "FIELD_TYPE"):
                val = int(val)
        elif kind == "fields":
            val = split_fields(val)
        out[key] = val
    if st.key == "buffer":
        out.update({"END_CAP_STYLE": 0, "JOIN_STYLE": 0, "MITER_LIMIT": 2})
    if st.key == "calc":
        out.update({"FIELD_LENGTH": 0, "FIELD_PRECISION": 0})
    if st.key == "simplify":
        out["METHOD"] = 0
    return out


def step_alg_id(step: dict) -> str:
    st = STEP_TYPES[step["type"]]
    return st.alg_id or str(step.get("params", {}).get("ALG_ID", "")).strip()


def dumps(workflows: Dict[str, list]) -> str:
    return json.dumps(workflows, indent=1, sort_keys=True)


def loads(text: str) -> Dict[str, list]:
    data = json.loads(text or "{}")
    if not isinstance(data, dict):
        raise ValueError("A workflow file must contain a JSON object.")
    out = {}
    for name, steps in data.items():
        if not isinstance(steps, list):
            raise ValueError(f"Workflow {name!r} is not a list of steps.")
        clean = []
        for s in steps:
            if not isinstance(s, dict) or s.get("type") not in STEP_TYPES:
                raise ValueError(f"Workflow {name!r} has an unknown step: {s!r}")
            clean.append({"type": s["type"], "params": dict(s.get("params", {}))})
        out[str(name)] = clean
    return out
