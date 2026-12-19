"""Table Join: join a table (CSV, Excel, any layer) to a layer by a key, with a
match report shown before the join runs."""

import os

from qgis.core import QgsProject, QgsVectorLayer
from qgis.gui import QgsFieldComboBox
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from . import style
from ..core import joins
from ..core.jobs import join_keys_job
from ..core.steps import table_join_steps
from .page_base import ToolPage
from .widgets import FieldCheckList, LayerComboBox

TABLE_FILTER = ("Tables (*.csv *.txt *.tsv *.xlsx *.xls *.ods *.dbf *.gpkg *.sqlite);;"
                "All files (*.*)")


def load_table_file(path):
    """Open a CSV / Excel / other table file as a layer (not yet in the project)."""
    name = os.path.splitext(os.path.basename(path))[0]
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".txt", ".tsv"):
        delim = "\\t" if ext == ".tsv" else ""
        uri = QUrl.fromLocalFile(path).toString() + \
            "?type=csv&detectTypes=yes&geomType=none&trimFields=yes" + \
            (f"&delimiter={delim}" if delim else "")
        lyr = QgsVectorLayer(uri, name, "delimitedtext")
        if lyr.isValid():
            return lyr
    lyr = QgsVectorLayer(path, name, "ogr")
    return lyr if lyr.isValid() else None


class TableJoinPage(ToolPage):
    TITLE = "Table Join"
    DESCRIPTION = ("Join the columns of a table (CSV, Excel or any layer) to a layer by a "
                   "shared key. Press Check to see how many keys match before joining.")
    OPERATION = "table_join"

    def build(self):
        self.report = None
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form, "Layer:")
        self.lkey_cb = QgsFieldComboBox()
        form.addRow("Layer key:", self.lkey_cb)
        self.table_cb = LayerComboBox()
        self._layer_combos.append(self.table_cb)
        trow = QHBoxLayout()
        trow.addWidget(self.table_cb, 1)
        browse = QPushButton("Add file...")
        browse.setToolTip("Load a CSV / Excel / other table file into the project")
        browse.clicked.connect(self.browse_table)
        trow.addWidget(browse)
        form.addRow("Table:", trow)
        self.tkey_cb = QgsFieldComboBox()
        form.addRow("Table key:", self.tkey_cb)
        self.layer_cb.layerChanged.connect(self._on_layer)
        self.table_cb.layerChanged.connect(self._on_table)
        self.lkey_cb.fieldChanged.connect(lambda _f: self._clear_report())
        self.tkey_cb.fieldChanged.connect(lambda _f: self._clear_report())

        oform = self.group("Options", QFormLayout())
        self.norm_chk = QCheckBox("Normalize keys (trim spaces, ignore case, ignore leading "
                                  "zeros, 12.0 = 12)")
        self.norm_chk.setChecked(True)
        self.norm_chk.toggled.connect(lambda _b: self._clear_report())
        oform.addRow("", self.norm_chk)
        self.prefix = QLineEdit()
        self.prefix.setPlaceholderText("optional, e.g. t_")
        self.prefix.setToolTip("Added in front of every joined field name, to avoid clashes "
                               "with the layer's fields")
        oform.addRow("Field prefix:", self.prefix)
        self.discard_chk = QCheckBox("Drop layer features without a match")
        oform.addRow("", self.discard_chk)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        from qgis.PyQt.QtWidgets import QGroupBox
        fbox = QGroupBox("Table fields to add")
        fl = QVBoxLayout(fbox)
        self.fields = FieldCheckList()
        fl.addWidget(self.fields, 1)
        frow = QHBoxLayout()
        for text, st in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, s=st: self.fields.set_all(s))
            frow.addWidget(b)
        frow.addStretch(1)
        fl.addLayout(frow)
        mid.addWidget(fbox, 1)
        rbox = QGroupBox("Match report")
        rl = QVBoxLayout(rbox)
        self.report_lbl = QLabel("Press <b>Check</b> to compare the keys.")
        self.report_lbl.setWordWrap(True)
        rl.addWidget(self.report_lbl, 1)
        self.unmatched_btn = QPushButton("Show unmatched keys")
        self.unmatched_btn.setEnabled(False)
        self.unmatched_btn.clicked.connect(self.show_unmatched)
        rl.addWidget(self.unmatched_btn)
        mid.addWidget(rbox, 1)

        self.add_output("join_output")
        chk = QPushButton("Check")
        style.set_role(chk, "secondary", "search.svg", "Compare the keys and show the match report")
        chk.clicked.connect(self.check)
        self.footer.addWidget(chk)
        self.add_run("Join", self.run_join)

    def _on_layer(self, layer):
        self.lkey_cb.setLayer(layer)
        self._guess_keys()
        self._clear_report()

    def _on_table(self, table):
        self.tkey_cb.setLayer(table)
        self.fields.set_fields(table.fields().names() if table else [],
                               checked=table.fields().names() if table else [], keep=False)
        self._guess_keys()
        self._clear_report()

    def _guess_keys(self):
        """Pick a shared field name as the key when there is one."""
        lyr, tab = self.layer_cb.current_layer(), self.table_cb.current_layer()
        if lyr is None or tab is None:
            return
        tnames = {n.lower(): n for n in tab.fields().names()}
        for n in lyr.fields().names():
            if n.lower() in tnames and n.lower() not in ("fid", "ogc_fid"):
                self.lkey_cb.setField(n)
                self.tkey_cb.setField(tnames[n.lower()])
                return

    def _clear_report(self):
        self.report = None
        self.report_lbl.setText("Press <b>Check</b> to compare the keys.")
        self.unmatched_btn.setEnabled(False)

    def browse_table(self):
        start = self.db.get_setting("last_dir", "") or os.path.expanduser("~")
        path, _f = QFileDialog.getOpenFileName(self, "Add table", start, TABLE_FILTER)
        if not path:
            return
        lyr = load_table_file(path)
        if lyr is None:
            self.dlg.show_error(self.TITLE, f"Could not read {path}.")
            return
        QgsProject.instance().addMapLayer(lyr)
        self.db.set_setting("last_dir", os.path.dirname(path))
        self.dlg.refresh_layers(show_loader=False)
        self.table_cb.select_layer_id(lyr.id())

    def _inputs(self):
        layer, table = self.layer_cb.current_layer(), self.table_cb.current_layer()
        if not self.check_input(layer, self.sel_chk) or not self.check_input(table, name="Table"):
            return None
        lk, tk = self.lkey_cb.currentField(), self.tkey_cb.currentField()
        if not lk or not tk:
            self.dlg.show_error(self.TITLE, "Choose the key field of the layer and the table.")
            return None
        if layer.id() == table.id():
            self.dlg.show_error(self.TITLE, "Layer and table must be different.")
            return None
        return layer, table, lk, tk

    def check(self, then=None):
        if self.busy():
            return
        inp = self._inputs()
        if inp is None:
            return
        layer, table, lk, tk = inp
        ltype = layer.fields().field(lk).typeName()
        ttype = table.fields().field(tk).typeName()
        fn = join_keys_job(layer, lk, table, tk, self.selected(self.sel_chk))
        norm = self.norm_chk.isChecked()

        def _show(res):
            if res is None:
                return
            lkeys, tkeys = res
            self.report = joins.match_report(lkeys, tkeys, norm, ltype, ttype)
            self._render()
            if then:
                then()

        self.dlg.run_callable(fn, "Comparing keys", self.OPERATION,
                              {"layer": layer.name(), "table": table.name()},
                              on_success=_show)

    def _render(self):
        r = self.report
        pct = (100.0 * r.matched / r.layer_total) if r.layer_total else 0
        lines = [f"<span style='color:#5cb85c'><b>✔ Matched: {r.matched:,}</b></span> of "
                 f"{r.layer_total:,} layer feature(s) ({pct:.0f}%)"]
        for w in r.warnings():
            lines.append(f"<span style='color:#d4932c'>⚠ {w}</span>")
        if r.matched == 0 and r.layer_total:
            lines.append("<span style='color:#d9534f'><b>No key matches.</b> Check the key "
                         "fields or tick 'Normalize keys'.</span>")
        self.report_lbl.setText("<br>".join(lines))
        self.unmatched_btn.setEnabled(bool(r.unmatched_layer or r.unused_table
                                           or r.duplicate_table_keys))

    def show_unmatched(self):
        r = self.report
        if r is None:
            return
        text = []
        for title, items in (("Layer keys without a table match", r.unmatched_layer),
                             ("Table keys never used", r.unused_table),
                             ("Duplicate table keys", r.duplicate_table_keys)):
            if items:
                text.append(f"# {title} ({len(items):,})")
                text += [str(v) for v in items[:2000]]
                if len(items) > 2000:
                    text.append("...")
                text.append("")
        d = QDialog(self)
        d.setWindowTitle("VectorForge — Unmatched keys")
        d.resize(420, 480)
        lay = QVBoxLayout(d)
        ed = QPlainTextEdit("\n".join(text))
        ed.setReadOnly(True)
        lay.addWidget(ed)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        d.exec()

    def run_join(self):
        if self.busy():
            return
        if self.report is None:
            self.check(then=self._join_after_check)
            return
        self._join_after_check()

    def _join_after_check(self):
        r = self.report
        if r is not None and r.matched == 0 and r.layer_total:
            if not self.dlg.ask("No matches", "No key matched. Join anyway?"):
                return
        inp = self._inputs()
        if inp is None:
            return
        layer, table, lk, tk = inp
        fields = self.fields.checked()
        if not fields:
            self.dlg.show_error(self.TITLE, "Tick at least one table field to add.")
            return
        out = self.resolve_output(f"{layer.name()}_joined")
        if not out:
            return
        steps = table_join_steps(layer, lk, table, tk, fields,
                                 joins.clean_prefix(self.prefix.text()),
                                 self.discard_chk.isChecked(), self.norm_chk.isChecked(),
                                 out, self.selected(self.sel_chk), self.db.temp_path)
        self.run_steps(steps, "Joining table", {"layer": layer.name(), "table": table.name(),
                                                "keys": [lk, tk]},
                       out, self.output_name(out, f"{layer.name()}_joined"))
