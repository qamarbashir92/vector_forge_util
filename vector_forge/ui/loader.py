"""Animated "Loader" overlay.

While shown it covers the whole dialog, swallows mouse/keyboard input (so
buttons cannot be clicked twice), animates a spinner, and shows the current
step, progress and an optional Cancel button.
"""

import time

from qgis.PyQt.QtCore import QEvent, QRectF, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QPainter, QPen
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MIN_VISIBLE_S = 0.35  # keep the loader up long enough to be noticed


class Spinner(QWidget):
    def __init__(self, parent=None, size=54):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self._timer.start()

    def stop(self):
        self._timer.stop()

    def _tick(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = 5
        rect = QRectF(w, w, self.width() - 2 * w, self.height() - 2 * w)
        track = QPen(QColor(200, 210, 225), w)
        p.setPen(track)
        p.drawEllipse(rect)
        arc = QPen(QColor(32, 120, 210), w)
        arc.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(arc)
        p.drawArc(rect, -self._angle * 16, 100 * 16)
        p.end()


class LoaderOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._cancel_cb = None
        self._shown_at = 0.0
        self._hide_pending = False

        card = QFrame(self)
        card.setObjectName("vfLoaderCard")
        card.setStyleSheet(
            "#vfLoaderCard { background: palette(window); border: 1px solid #8aa;"
            " border-radius: 10px; }")
        card.setMinimumWidth(320)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 20)
        self.spinner = Spinner(card)
        lay.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel("Working...", card)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f = self.title.font()
        f.setBold(True)
        f.setPointSize(f.pointSize() + 1)
        self.title.setFont(f)
        lay.addWidget(self.title)
        self.message = QLabel("", card)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        lay.addWidget(self.message)
        self.progress = QProgressBar(card)
        self.progress.setRange(0, 0)  # indeterminate until a value arrives
        self.progress.setTextVisible(True)
        lay.addWidget(self.progress)
        self.cancel_btn = QPushButton("Cancel", card)
        self.cancel_btn.clicked.connect(self._on_cancel)
        lay.addWidget(self.cancel_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        self.card = card

        parent.installEventFilter(self)
        self.hide()

    # ------------------------------------------------------------ public API
    def start(self, title: str, message: str = "", cancel_cb=None):
        self._hide_pending = False
        self._cancel_cb = cancel_cb
        self.title.setText(title)
        self.message.setText(message)
        self.progress.setRange(0, 0)
        self.cancel_btn.setVisible(cancel_cb is not None)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Cancel")
        self._fit()
        self.show()
        self.raise_()
        self.setFocus()
        self.spinner.start()
        self._shown_at = time.monotonic()
        QApplication.processEvents()  # paint now, even if main-thread work follows

    def set_progress(self, percent: float, message: str = ""):
        if self.progress.maximum() == 0:
            self.progress.setRange(0, 100)
        self.progress.setValue(int(max(0, min(100, percent))))
        if message:
            self.message.setText(message)

    def set_message(self, message: str):
        self.message.setText(message)

    def stop(self, callback=None):
        """Hide (after the minimum visible time), then call ``callback``."""
        remaining = MIN_VISIBLE_S - (time.monotonic() - self._shown_at)
        self._hide_pending = True

        def _do():
            if not self._hide_pending:
                return  # restarted meanwhile
            self._hide_pending = False
            self.spinner.stop()
            self.hide()
            if callback:
                callback()

        if remaining > 0:
            QTimer.singleShot(int(remaining * 1000), _do)
        else:
            _do()

    # -------------------------------------------------------------- internals
    def _on_cancel(self):
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Cancelling...")
        if self._cancel_cb:
            self._cancel_cb()

    def _fit(self):
        self.setGeometry(self.parentWidget().rect())
        self.card.adjustSize()
        self.card.move((self.width() - self.card.width()) // 2,
                       (self.height() - self.card.height()) // 2)

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self._fit()
        return False

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        p.end()

    # Swallow input so nothing underneath can be clicked while busy.
    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()

    def mouseDoubleClickEvent(self, e):
        e.accept()

    def wheelEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.cancel_btn.isVisible():
            self._on_cancel()
        e.accept()
