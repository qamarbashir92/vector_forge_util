"""Processing step builders for the VectorForge tools (need QGIS).

Each builder returns a list of ``worker.Step`` for ``ProcessingPipeline``.
``tmp`` is a callable ``tmp(stem) -> path`` for intermediate files.
"""

import os
from typing import Callable, List, Optional, Sequence

from qgis.core import (
    QgsApplication,
    QgsExpression,
    QgsProcessingFeatureSourceDefinition,
    QgsVectorLayer,
)

from . import exporter, joins, workflows
from .mapper import quote_field
from .worker import Step

TmpFn = Callable[[str], str]


def source(layer: QgsVectorLayer, selected_only: bool = False):
    """Processing input for a layer, optionally limited to its selection."""
    if selected_only:
        return QgsProcessingFeatureSourceDefinition(layer.id(), True)
    return layer


def has_param(alg_id: str, name: str) -> bool:
    alg = QgsApplication.processingRegistry().algorithmById(alg_id)
    return alg is not None and alg.parameterDefinition(name) is not None


def has_alg(alg_id: str) -> bool:
    return QgsApplication.processingRegistry().algorithmById(alg_id) is not None


def save_step(key: str, input_ref, path: str, label: str, table: str = "",
              layer_options: Sequence[str] = (), overwrite_layer: bool = False) -> Step:
    """Write ``input_ref`` (layer, source definition or a callable on results)
    to ``path``. ``table`` writes a named layer into a multi-layer file."""
    use_save = has_alg("native:savefeatures")
    can_layer = use_save and has_param("native:savefeatures", "LAYER_NAME") and \
        has_param("native:savefeatures", "ACTION_ON_EXISTING_FILE")

    def _params(results):
        inp = input_ref(results) if callable(input_ref) else input_ref
        if table and not can_layer:
            return {"INPUT": inp, "EXPRESSION": "TRUE",
                    "OUTPUT": exporter.ogr_table_uri(path, table)}
        if not use_save:
            return {"INPUT": inp, "EXPRESSION": "TRUE", "OUTPUT": path}
        p = {"INPUT": inp, "OUTPUT": path}
        if table:
            p["LAYER_NAME"] = table
            p["ACTION_ON_EXISTING_FILE"] = 1 if overwrite_layer else 0
        if layer_options and has_param("native:savefeatures", "LAYER_OPTIONS"):
            p["LAYER_OPTIONS"] = ";".join(layer_options)
        return p

    alg = "native:savefeatures" if use_save and (not table or can_layer) \
        else "native:extractbyexpression"
    return Step(key, alg, _params, label)


# --------------------------------------------------------------- health fix
def health_fix_steps(layer, selected_only: bool, actions: Sequence[str],
                     drop_fields: Sequence[str], out_path: str, tmp: TmpFn) -> List[Step]:
    """actions ⊂ {invalid, empty, dup_geom, multipart, null_fields}, applied
    in a safe order; the last step writes ``out_path``."""
    plan = []
    if "invalid" in actions:
        plan.append(("fix", "native:fixgeometries", {}, "Fix geometries"))
    if "empty" in actions:
        plan.append(("nonempty", "native:extractbyexpression",
                     {"EXPRESSION": "NOT is_empty_or_null($geometry)"},
                     "Remove empty geometries"))
    if "dup_geom" in actions:
        plan.append(("dedupe", "native:deleteduplicategeometries", {},
                     "Remove duplicate geometries"))
    if "multipart" in actions:
        plan.append(("multi", "native:promotetomulti", {}, "Promote to multipart"))
    if "null_fields" in actions and drop_fields:
        plan.append(("dropfields", "native:deletecolumn", {"COLUMN": list(drop_fields)},
                     "Drop empty fields"))
    return chain(source(layer, selected_only), plan, out_path, tmp)


def chain(first_input, plan: Sequence[tuple], out_path: str, tmp: TmpFn,
          prefix: str = "") -> List[Step]:
    """Link ``(key, alg_id, params, label)`` items: each reads the previous
    output, the last writes ``out_path``."""
    steps: List[Step] = []
    prev_key = None
    for i, (key, alg, params, label) in enumerate(plan):
        key = prefix + key
        last = i == len(plan) - 1
        out = out_path if last else tmp(key or "step")

        def _p(results, prev=prev_key, params=params, out=out):
            p = dict(params)
            p["INPUT"] = results[prev]["OUTPUT"] if prev else first_input
            p["OUTPUT"] = out
            return p

        steps.append(Step(key, alg, _p, label))
        prev_key = key
    return steps


# -------------------------------------------------------------- batch export
def export_steps(targets: Sequence[exporter.ExportTarget], fmt: exporter.Format,
                 layers_by_id: dict, selected_only: bool, target_crs,
                 tmp: TmpFn) -> List[Step]:
    steps = []
    for i, t in enumerate(targets):
        lyr = layers_by_id[t.layer_id]
        inp = source(lyr, selected_only and lyr.selectedFeatureCount() > 0)
        key = f"l{i}"
        if target_crs is not None and target_crs.isValid() and lyr.isSpatial() \
                and lyr.crs() != target_crs:
            steps.append(Step(key + "_rp", "native:reprojectlayer",
                              {"INPUT": inp, "TARGET_CRS": target_crs,
                               "OUTPUT": tmp(key + "_reprojected")},
                              f"Reproject {t.layer_name}"))
            inp = (lambda r, k=key + "_rp": r[k]["OUTPUT"])
        steps.append(save_step(key, inp, t.path, f"Export {t.layer_name}",
                               table=t.table if fmt.multi_layer and len(
                                   {x.path for x in targets}) == 1 else "",
                               layer_options=fmt.layer_options,
                               overwrite_layer=i > 0 or os.path.exists(t.path)))
    return steps


# ------------------------------------------------------- split by attribute
def value_expression(field_name: str, value) -> str:
    f = quote_field(field_name)
    if value is None:
        return f"{f} IS NULL"
    return f"{f} = {QgsExpression.quotedValue(value)}"


def split_steps(layer, field_name: str, plan: Sequence[tuple], selected_only: bool,
                fmt: exporter.Format) -> List[Step]:
    steps = []
    for i, (value, path) in enumerate(plan):
        steps.append(Step(f"s{i}", "native:extractbyexpression",
                          {"INPUT": source(layer, selected_only),
                           "EXPRESSION": value_expression(field_name, value),
                           "OUTPUT": path},
                          f"Write {os.path.basename(path)}"))
    return steps


# ------------------------------------------------------------- table join
def table_join_steps(layer, layer_field: str, table, table_field: str,
                     fields_to_copy: Sequence[str], prefix: str, discard: bool,
                     normalize: bool, out_path: str, selected_only: bool,
                     tmp: TmpFn) -> List[Step]:
    key = "__vf_key"
    if not normalize:
        return [Step("join", "native:joinattributestable",
                     {"INPUT": source(layer, selected_only), "FIELD": layer_field,
                      "INPUT_2": table, "FIELD_2": table_field,
                      "FIELDS_TO_COPY": list(fields_to_copy), "METHOD": 1,
                      "DISCARD_NONMATCHING": discard, "PREFIX": prefix,
                      "OUTPUT": out_path}, "Join table")]
    calc = {"FIELD_NAME": key, "FIELD_TYPE": 2, "FIELD_LENGTH": 0, "FIELD_PRECISION": 0}
    steps = [
        Step("key_layer", "native:fieldcalculator",
             dict(calc, INPUT=source(layer, selected_only),
                  FORMULA=joins.normalize_expression(quote_field(layer_field)),
                  OUTPUT=tmp("join_layer_key")), "Normalize layer keys"),
        Step("key_table", "native:fieldcalculator",
             dict(calc, INPUT=table,
                  FORMULA=joins.normalize_expression(quote_field(table_field)),
                  OUTPUT=tmp("join_table_key")), "Normalize table keys"),
        Step("join", "native:joinattributestable",
             lambda r: {"INPUT": r["key_layer"]["OUTPUT"], "FIELD": key,
                        "INPUT_2": r["key_table"]["OUTPUT"], "FIELD_2": key,
                        "FIELDS_TO_COPY": list(fields_to_copy) or
                        [f for f in table.fields().names()],
                        "METHOD": 1, "DISCARD_NONMATCHING": discard, "PREFIX": prefix,
                        "OUTPUT": tmp("joined")}, "Join table"),
        Step("final", "native:deletecolumn",
             lambda r: {"INPUT": r["join"]["OUTPUT"],
                        "COLUMN": [key], "OUTPUT": out_path},
             "Write output"),
    ]
    return steps


# ----------------------------------------------------------- spatial join
def spatial_join_steps(mode: str, target, join, selected_only: bool, out_path: str,
                       predicates: Sequence[str] = ("intersect",), fields=(),
                       method: int = 0, summaries=(), discard=False, prefix="",
                       neighbors=1, max_distance: Optional[float] = None) -> List[Step]:
    inp = source(target, selected_only)
    if mode == "summary":
        return [Step("join", "native:joinbylocationsummary",
                     {"INPUT": inp, "JOIN": join,
                      "PREDICATE": joins.predicate_indexes(predicates),
                      "JOIN_FIELDS": list(fields),
                      "SUMMARIES": joins.summary_indexes(summaries),
                      "DISCARD_NONMATCHING": discard, "OUTPUT": out_path},
                     "Join by location (summary)")]
    if mode == "nearest":
        return [Step("join", "native:joinbynearest",
                     {"INPUT": inp, "INPUT_2": join, "FIELDS_TO_COPY": list(fields),
                      "DISCARD_NONMATCHING": discard, "PREFIX": prefix,
                      "NEIGHBORS": int(neighbors),
                      "MAX_DISTANCE": max_distance if max_distance else None,
                      "OUTPUT": out_path}, "Join by nearest")]
    return [Step("join", "native:joinattributesbylocation",
                 {"INPUT": inp, "JOIN": join,
                  "PREDICATE": joins.predicate_indexes(predicates),
                  "JOIN_FIELDS": list(fields), "METHOD": int(method),
                  "DISCARD_NONMATCHING": discard, "PREFIX": prefix,
                  "OUTPUT": out_path}, "Join by location")]


# -------------------------------------------------------------- simplify
def simplify_steps(layer, selected_only: bool, method: int, tolerance: float,
                   out_path: str) -> List[Step]:
    return [Step("simplify", "native:simplifygeometries",
                 {"INPUT": source(layer, selected_only), "METHOD": int(method),
                  "TOLERANCE": float(tolerance), "OUTPUT": out_path}, "Simplify")]


# ---------------------------------------------------- attribute editor
def refactor_steps(layer, selected_only: bool, mapping: list, out_path: str) -> List[Step]:
    return [Step("refactor", "native:refactorfields",
                 {"INPUT": source(layer, selected_only), "FIELDS_MAPPING": mapping,
                  "OUTPUT": out_path}, "Rewrite fields")]


def copy_steps(layer, selected_only: bool, out_path: str) -> List[Step]:
    return [save_step("copy", source(layer, selected_only), out_path, "Copy layer")]


# ------------------------------------------------------------- workflows
def workflow_steps(layer, wf_steps: Sequence[dict], out_path: str, tmp: TmpFn,
                   selected_only: bool = False, prefix: str = "") -> List[Step]:
    plan = []
    for i, s in enumerate(wf_steps):
        alg = workflows.step_alg_id(s)
        if not has_alg(alg):
            raise RuntimeError(f"Step {i + 1}: Processing tool '{alg}' is not available.")
        plan.append((f"w{i}", alg, workflows.step_params(s), workflows.describe(s)))
    return chain(source(layer, selected_only), plan, out_path, tmp, prefix)
