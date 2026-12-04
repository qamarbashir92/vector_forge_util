"""Geoprocessing jobs for VectorForge.

Each job validates its inputs and produces a list of ``worker.Step`` objects
(Processing algorithm id + params). The UI runs those steps in the background
through ``worker.ProcessingPipeline``; ``run_steps_sync`` runs the very same
steps with ``processing.run`` (used by scripts / integration tests).
"""

import os
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.core import (
    QgsApplication,
    QgsFeatureRequest,
    QgsProcessingFeedback,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
    QgsVirtualLayerDefinition,
)

from . import mapper, paths, sql_helpers
from .qgis_utils import field_definitions, open_file_sources
from .worker import Step, make_context


class JobError(Exception):
    """Raised for user-facing validation problems."""


def _check_layer(layer: Optional[QgsVectorLayer], label: str) -> List[str]:
    if layer is None:
        return [f"{label} is not selected."]
    if not layer.isValid():
        return [f"{label} '{layer.name()}' is not valid (data source missing?)."]
    if layer.featureCount() == 0:
        return [f"{label} '{layer.name()}' is empty."]
    return []


def _check_output(output_path: str) -> List[str]:
    err = paths.validate_output_path(output_path, open_file_sources())
    return [err] if err else []


# --------------------------------------------------------------------- merge
def crs_label(layer: Optional[QgsVectorLayer]) -> str:
    """'EPSG:4326 - WGS 84' / 'No CRS' / 'No geometry (table)'."""
    if layer is None:
        return ""
    if not layer.isSpatial():
        return "No geometry (table)"
    crs = layer.crs()
    if not crs.isValid():
        return "No CRS / unknown"
    auth = crs.authid() or "Custom CRS"
    desc = crs.description()
    return f"{auth} - {desc}" if desc and desc != auth else auth


class MergeJob:
    """Align the 2nd layer's schema to the mapping, check CRSs, merge.

    If the CRSs differ the merge is refused unless ``reproject_secondary`` is
    True, in which case the 2nd layer is reprojected to the primary CRS first.
    """

    def __init__(self, primary: QgsVectorLayer, secondary: QgsVectorLayer,
                 rows: Sequence[mapper.MappingRow], output_path: str,
                 keep_source_fields: bool = False, temp_path_factory=None,
                 reproject_secondary: bool = False):
        self.primary = primary
        self.secondary = secondary
        self.rows = list(rows)
        self.output_path = (output_path or "").strip()
        self.keep_source_fields = keep_source_fields
        self.reproject_secondary = reproject_secondary
        self._tmp = temp_path_factory or _default_tmp

    def crs_mismatch(self) -> bool:
        """True if both layers are spatial and their CRSs differ."""
        if self.primary is None or self.secondary is None:
            return False
        if not (self.primary.isSpatial() and self.secondary.isSpatial()):
            return False
        return self.primary.crs() != self.secondary.crs()

    def crs_errors(self) -> List[str]:
        """CRS problems that block the merge (independent of other checks)."""
        errs = []
        p, s = self.primary, self.secondary
        if p is None or s is None or not (p.isSpatial() and s.isSpatial()):
            return errs
        if not p.crs().isValid():
            errs.append(f"Primary layer '{p.name()}' has no valid CRS. "
                        "Set its CRS in Layer Properties first.")
        if not s.crs().isValid():
            errs.append(f"2nd layer '{s.name()}' has no valid CRS. "
                        "Set its CRS in Layer Properties first.")
        if not errs and self.crs_mismatch() and not self.reproject_secondary:
            errs.append(
                f"CRS mismatch: primary is {crs_label(p)}, 2nd layer is {crs_label(s)}. "
                "Tick 'Reproject 2nd layer to primary CRS' to merge.")
        return errs

    def validate(self) -> mapper.ValidationResult:
        res = mapper.ValidationResult()
        res.errors += _check_layer(self.primary, "Primary layer")
        res.errors += _check_layer(self.secondary, "2nd layer")
        if res.errors:
            return res
        if self.primary.id() == self.secondary.id():
            res.errors.append("Primary and 2nd layer must be different layers.")
        if self.primary.geometryType() != self.secondary.geometryType():
            res.errors.append(
                "Layers have different geometry types and cannot be merged "
                f"({self.primary.name()} vs {self.secondary.name()}).")
        res.errors += self.crs_errors()
        res.errors += _check_output(self.output_path)
        ext = os.path.splitext(self.output_path)[1]
        m = mapper.validate_mapping(
            self.rows, ext, secondary_fields=self.secondary.fields().names(),
            drop_tracking_fields=not self.keep_source_fields)
        res.errors += m.errors
        res.warnings += m.warnings
        return res

    def needs_reprojection(self) -> bool:
        return self.crs_mismatch() and self.reproject_secondary

    def steps(self) -> List[Step]:
        """Processing steps for the merge. Always re-validates first, so a
        merge can never start with invalid inputs or mismatched CRSs."""
        res = self.validate()
        if res.errors:
            raise JobError("Cannot merge:\n• " + "\n• ".join(res.errors))
        defs = field_definitions(self.primary)
        p_map = mapper.build_refactor_mapping(self.rows, defs, "primary")
        s_map = mapper.build_refactor_mapping(self.rows, defs, "secondary")
        p_tmp = self._tmp("primary_aligned")
        s_tmp = self._tmp("secondary_aligned")
        steps = [
            Step("refactor_primary", "native:refactorfields",
                 {"INPUT": self.primary, "FIELDS_MAPPING": p_map, "OUTPUT": p_tmp},
                 "Align primary schema"),
            Step("refactor_secondary", "native:refactorfields",
                 {"INPUT": self.secondary, "FIELDS_MAPPING": s_map, "OUTPUT": s_tmp},
                 "Align 2nd layer schema"),
        ]
        sec_key = "refactor_secondary"
        if self.needs_reprojection():
            steps.append(Step(
                "reproject", "native:reprojectlayer",
                lambda r: {"INPUT": r["refactor_secondary"]["OUTPUT"],
                           "TARGET_CRS": self.primary.crs(),
                           "OUTPUT": self._tmp("secondary_reprojected")},
                "Reproject 2nd layer"))
            sec_key = "reproject"

        merge_out = self.output_path if self.keep_source_fields else self._tmp("merged")
        crs = self.primary.crs() if self.primary.isSpatial() else None
        steps.append(Step(
            "merge", "native:mergevectorlayers",
            lambda r: {"LAYERS": [r["refactor_primary"]["OUTPUT"], r[sec_key]["OUTPUT"]],
                       "CRS": crs, "OUTPUT": merge_out},
            "Merge layers"))
        if not self.keep_source_fields:
            steps.append(Step(
                "final", "native:deletecolumn",
                lambda r: {"INPUT": r["merge"]["OUTPUT"],
                           "COLUMN": list(mapper.MERGE_TRACKING_FIELDS),
                           "OUTPUT": self.output_path},
                "Write output"))
        return steps


# ----------------------------------------------------------------------- SQL
def build_virtual_layer(sources: Sequence[Tuple[str, QgsVectorLayer]], sql: str,
                        name: str = "vf_sql_result") -> QgsVectorLayer:
    """Create a QGIS Virtual Layer for ``sql``; ``sources`` = [(alias, layer)]."""
    errs = sql_helpers.validate_sql(sql)
    if errs:
        raise JobError("\n".join(errs))
    if not sources:
        raise JobError("Tick at least one layer to use in the query.")
    df = QgsVirtualLayerDefinition()
    for alias, lyr in sources:
        df.addSource(alias, lyr.id())
    df.setQuery(sql_helpers.strip_sql(sql))
    vl = QgsVectorLayer(df.toString(), name, "virtual")
    if not vl.isValid():
        msg = ""
        if vl.dataProvider() is not None:
            msg = vl.dataProvider().error().summary()
        msg = msg or vl.error().summary() or "Unknown error"
        raise JobError(f"SQL error:\n{msg}")
    return vl


def _flag(name: str):
    enum = getattr(getattr(QgsFeatureRequest, "Flag", None), name, None)
    if enum is None:
        from qgis.core import Qgis
        enum = getattr(Qgis.FeatureRequestFlag, name)
    return enum


def preview_job(layer: QgsVectorLayer, sample_size: int = 50):
    """Return a callable (for CallableTask) that counts rows and fetches a
    sample. The feature source is snapshotted here on the main thread."""
    source = QgsVectorLayerFeatureSource(layer)
    field_names = layer.fields().names()

    def _run(task):
        rows = []
        req = QgsFeatureRequest().setLimit(sample_size)
        req.setFlags(_flag("NoGeometry"))
        for f in source.getFeatures(req):
            rows.append([f[n] for n in field_names])
            if task.isCanceled():
                return None
        count = 0
        req2 = QgsFeatureRequest().setFlags(_flag("NoGeometry")).setNoAttributes()
        for _ in source.getFeatures(req2):
            count += 1
            if count % 5000 == 0:
                if task.isCanceled():
                    return None
        return {"fields": field_names, "rows": rows, "count": count}

    return _run


def sql_export_steps(vlayer: QgsVectorLayer, output_path: str) -> List[Step]:
    errs = _check_output(output_path)
    if errs:
        raise JobError("\n".join(errs))
    reg = QgsApplication.processingRegistry()
    if reg.algorithmById("native:savefeatures"):
        return [Step("export", "native:savefeatures",
                     {"INPUT": vlayer, "OUTPUT": output_path}, "Export SQL result")]
    return [Step("export", "native:extractbyexpression",
                 {"INPUT": vlayer, "EXPRESSION": "TRUE", "OUTPUT": output_path},
                 "Export SQL result")]


# ---------------------------------------------------------------- sync runner
def run_steps_sync(steps: Sequence[Step], feedback: Optional[QgsProcessingFeedback] = None
                   ) -> Dict[str, dict]:
    """Run steps in the current thread with ``processing.run``."""
    import processing  # QGIS Processing framework

    feedback = feedback or QgsProcessingFeedback()
    results: Dict[str, dict] = {}
    for step in steps:
        params = step.resolve(results)
        results[step.key] = processing.run(step.alg_id, params,
                                           context=make_context(), feedback=feedback)
    return results


def _default_tmp(stem: str) -> str:
    from .logdb import LogDB
    return LogDB().temp_path(stem)
