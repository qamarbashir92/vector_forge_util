"""Background execution for VectorForge.

* ``ProcessingPipeline`` runs a chain of Processing algorithms one after the
  other, each in a ``QgsProcessingAlgRunnerTask``. The algorithm's
  ``prepare()`` runs on the main thread (so project layers are snapshotted
  safely) and the heavy ``processAlgorithm()`` runs in QGIS's task manager
  thread pool, keeping the UI (and the loader animation) responsive on large
  datasets.
* ``CallableTask`` runs an arbitrary Python callable in a ``QgsTask``.

Both report progress, support cancellation and call back on the main thread.
"""

import traceback
from typing import Callable, List, Optional, Union

from qgis.core import (
    QgsApplication,
    QgsProcessingAlgRunnerTask,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsTask,
)
from qgis.PyQt.QtCore import QObject, pyqtSignal

from .qgis_utils import log_ignored_error, no_geometry_check_value

ParamsT = Union[dict, Callable[[dict], dict]]


class Step:
    """One Processing algorithm call in a pipeline.

    ``params`` may be a dict or a callable receiving the dict of results of all
    previous steps (keyed by step ``key``) and returning the params dict.
    """

    def __init__(self, key: str, alg_id: str, params: ParamsT, label: str = ""):
        self.key = key
        self.alg_id = alg_id
        self.params = params
        self.label = label or alg_id

    def resolve(self, results: dict) -> dict:
        return self.params(results) if callable(self.params) else dict(self.params)


def make_context() -> QgsProcessingContext:
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    try:
        ctx.setInvalidGeometryCheck(no_geometry_check_value())
    except Exception:  # noqa: BLE001
        log_ignored_error("Could not disable the invalid-geometry check.")
    return ctx


def feedback_errors(feedback: QgsProcessingFeedback, max_lines: int = 15) -> str:
    try:
        log = feedback.textLog() or ""
    except AttributeError:
        log = ""
    lines = [ln for ln in log.splitlines() if ln.strip()]
    return "\n".join(lines[-max_lines:])


class ProcessingPipeline(QObject):
    """Run ``steps`` sequentially in background tasks.

    Signals
    -------
    progress(float percent_overall, str message)
    finished(bool ok, dict results_by_step_key, str error_message)
    """

    progress = pyqtSignal(float, str)
    finished = pyqtSignal(bool, dict, str)

    def __init__(self, steps: List[Step], parent=None):
        super().__init__(parent)
        self.steps = steps
        self.results: dict = {}
        self._index = -1
        self._cancelled = False
        self._task = None
        self._alg = None
        self._context = None
        self._feedback: Optional[QgsProcessingFeedback] = None
        self._done = False

    # ---------------------------------------------------------------- public
    def start(self):
        self._run_next()

    def cancel(self):
        self._cancelled = True
        if self._feedback is not None:
            self._feedback.cancel()

    # --------------------------------------------------------------- private
    def _emit_progress(self, step_pct: float):
        n = max(len(self.steps), 1)
        overall = (self._index + step_pct / 100.0) / n * 100.0
        step = self.steps[self._index]
        self.progress.emit(overall, f"Step {self._index + 1}/{n}: {step.label}")

    def _finish(self, ok: bool, error: str = ""):
        if self._done:
            return
        self._done = True
        self._task = self._alg = self._context = self._feedback = None
        self.finished.emit(ok, self.results, error)

    def _run_next(self):
        if self._cancelled:
            self._finish(False, "Cancelled by user.")
            return
        self._index += 1
        if self._index >= len(self.steps):
            self._finish(True)
            return
        step = self.steps[self._index]
        try:
            params = step.resolve(self.results)
            alg = QgsApplication.processingRegistry().createAlgorithmById(step.alg_id)
            if alg is None:
                raise RuntimeError(f"Processing algorithm '{step.alg_id}' is not available.")
            ok, msg = alg.checkParameterValues(params, make_context())
            if not ok:
                raise RuntimeError(f"{step.label}: {msg}")
        except Exception as exc:  # noqa: BLE001
            self._finish(False, str(exc))
            return

        self._alg = alg
        self._context = make_context()
        self._feedback = QgsProcessingFeedback()
        self._feedback.progressChanged.connect(self._emit_progress)
        self._emit_progress(0)
        self._task = QgsProcessingAlgRunnerTask(alg, params, self._context, self._feedback)
        self._task.executed.connect(self._on_executed)
        QgsApplication.taskManager().addTask(self._task)

    def _on_executed(self, successful: bool, results: dict):
        step = self.steps[self._index]
        if self._cancelled or (self._feedback and self._feedback.isCanceled()):
            self._finish(False, "Cancelled by user.")
            return
        if not successful:
            detail = feedback_errors(self._feedback) if self._feedback else ""
            self._finish(False, f"{step.label} failed.\n{detail}".strip())
            return
        self.results[step.key] = dict(results or {})
        self._run_next()


class CallableTask(QgsTask):
    """Run ``fn(task)`` in a background thread; ``on_done(ok, result, error)``
    is called on the main thread. ``fn`` may call ``task.setProgress`` and
    should poll ``task.isCanceled()``."""

    def __init__(self, description: str, fn: Callable, on_done: Callable):
        flag = getattr(getattr(QgsTask, "Flag", None), "CanCancel", None)
        super().__init__(description, flag if flag is not None else QgsTask.CanCancel)
        self.fn = fn
        self.on_done = on_done
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.fn(self)
            return not self.isCanceled()
        except Exception:  # noqa: BLE001
            self.error = traceback.format_exc()
            return False

    def finished(self, ok):
        err = self.error or ("Cancelled by user." if self.isCanceled() else "")
        self.on_done(bool(ok), self.result, err)
