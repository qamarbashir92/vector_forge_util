"""Shared look of VectorForge buttons.

Buttons get a *role* (a Qt dynamic property, ``vfRole``) and the main dialog's
style sheet styles each role, with hover / pressed / focus / disabled states
that work on light and dark QGIS themes:

* ``primary``   – the main action of a page (Run, Merge & Export, Join...)
* ``secondary`` – an intermediate step (Scan, Check, Find, Preview...)
* ``danger``    – destructive actions (delete from layer, clear history)
* ``normal``    – every other push button of the plugin

Only buttons with a role are styled, so QGIS widgets embedded in the dialog
(the Processing tool dialog in *Data Tools*) keep their native look.
"""

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import QPushButton

ROLE = "vfRole"
ROLES = ("primary", "secondary", "danger", "normal")


def set_role(btn, role, icon=None, tip=None):
    """Give ``btn`` a role (and optionally a QGIS theme icon / tooltip)."""
    btn.setProperty(ROLE, role)
    # narrow fixed-width buttons (↶ ↷ A− A+ ...) need little padding to fit
    btn.setProperty("vfCompact", btn.maximumWidth() <= 48)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon:
        qicon = QgsApplication.getThemeIcon(icon)
        if not qicon.isNull():
            btn.setIcon(qicon)
            btn.setIconSize(QSize(16, 16))
    if tip:
        btn.setToolTip(tip)
    if role == "primary":
        btn.setMinimumHeight(30)
        btn.setMinimumWidth(max(btn.minimumWidth(), 120))
    # re-apply the style sheet if the button is already shown
    st = btn.style()
    st.unpolish(btn)
    st.polish(btn)
    return btn


def polish_buttons(widget):
    """Give every push button under ``widget`` that has no role the
    ``normal`` role (pointer cursor + consistent hover / pressed look)."""
    for btn in widget.findChildren(QPushButton):
        if not btn.property(ROLE):
            set_role(btn, "normal")


def stylesheet(dark: bool) -> str:
    if dark:
        c = dict(accent="#3b8eea", accent_hover="#5aa2f0", accent_pressed="#2470c4",
                 accent_text="#ffffff", tint="rgba(59,142,234,0.18)",
                 tint_pressed="rgba(59,142,234,0.32)", outline_text="#8cc4ff",
                 normal_bg="#3a3a3a", normal_hover="#454545", normal_pressed="#2e2e2e",
                 border="#5a5a5a", text="#eeeeee",
                 dis_bg="#333333", dis_text="#7a7a7a", dis_border="#444444",
                 danger="#e06c6c", danger_hover="#c94f4f", danger_tint="rgba(224,108,108,0.15)")
    else:
        c = dict(accent="#1f6fd1", accent_hover="#2f80e6", accent_pressed="#1859a8",
                 accent_text="#ffffff", tint="rgba(31,111,209,0.10)",
                 tint_pressed="rgba(31,111,209,0.22)", outline_text="#1859a8",
                 normal_bg="#fbfbfb", normal_hover="#eef4fc", normal_pressed="#dde8f6",
                 border="#b9bec6", text="#202020",
                 dis_bg="#efefef", dis_text="#a0a0a0", dis_border="#d6d6d6",
                 danger="#c0392b", danger_hover="#a93226", danger_tint="rgba(192,57,43,0.08)")
    return """
QPushButton[vfRole] {{
    border-radius: 4px; padding: 4px 12px; min-height: 20px;
}}
QPushButton[vfCompact="true"] {{ padding: 2px 0px; }}
QPushButton[vfRole="normal"] {{
    background: {normal_bg}; color: {text}; border: 1px solid {border};
}}
QPushButton[vfRole="normal"]:hover {{ background: {normal_hover}; border-color: {accent}; }}
QPushButton[vfRole="normal"]:pressed {{ background: {normal_pressed}; }}
QPushButton[vfRole="normal"]:focus {{ border-color: {accent}; }}

QPushButton[vfRole="primary"] {{
    background: {accent}; color: {accent_text}; border: 1px solid {accent_pressed};
    font-weight: 600; padding: 5px 18px;
}}
QPushButton[vfRole="primary"]:hover {{ background: {accent_hover}; }}
QPushButton[vfRole="primary"]:pressed {{ background: {accent_pressed}; padding-top: 6px;
    padding-bottom: 4px; }}
QPushButton[vfRole="primary"]:focus {{ border: 2px solid {outline_text}; }}

QPushButton[vfRole="secondary"] {{
    background: transparent; color: {outline_text}; border: 1px solid {accent};
    font-weight: 600;
}}
QPushButton[vfRole="secondary"]:hover {{ background: {tint}; }}
QPushButton[vfRole="secondary"]:pressed {{ background: {tint_pressed}; }}

QPushButton[vfRole="danger"] {{
    background: transparent; color: {danger}; border: 1px solid {danger};
}}
QPushButton[vfRole="danger"]:hover {{ background: {danger}; color: #ffffff; }}
QPushButton[vfRole="danger"]:pressed {{ background: {danger_hover}; color: #ffffff; }}

QPushButton[vfRole]:disabled {{
    background: {dis_bg}; color: {dis_text}; border: 1px solid {dis_border};
}}
""".format(**c)
