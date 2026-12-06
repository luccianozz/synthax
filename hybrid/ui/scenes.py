"""Scenes bar: 8 slots. Left-click recalls, right-click saves, double-click renames."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QInputDialog, QLabel, QPushButton, QWidget


class SceneButton(QPushButton):
    """left = recall, right = save, double = rename. A single click is reported only
    after the double-click interval, so renaming never also recalls."""
    left = Signal()
    right = Signal()
    double = Signal()

    def __init__(self):
        super().__init__()
        self._single = QTimer(self)
        self._single.setSingleShot(True)
        self._single.setInterval(QApplication.doubleClickInterval())
        self._single.timeout.connect(self.left.emit)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.right.emit()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self._single.start()
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        self._single.stop()
        self.double.emit()


class ScenesBar(QWidget):
    recall = Signal(int)
    save = Signal(int)
    rename = Signal(int, str)
    quantize_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.buttons = []
        self.names = {}
        lay = QHBoxLayout(self)
        lay.addWidget(QLabel("<b>SCENES</b>"))
        self.pending_label = QLabel("")
        self.pending_label.setStyleSheet("color: #f9a825; font-weight: bold")
        self.pending_label.setFixedWidth(150)
        lay.addWidget(self.pending_label)
        for i in range(8):
            b = SceneButton()
            b.left.connect(lambda i=i: self.recall.emit(i))
            b.right.connect(lambda i=i: self.save.emit(i))
            b.double.connect(lambda i=i: self._rename(i))
            b.setToolTip("click: recall · right-click: save the current mix here · double-click: rename")
            self.buttons.append(b)
            lay.addWidget(b)
        lay.addWidget(QLabel("land on"))
        self.quantize = QComboBox()
        self.quantize.addItems(["bar", "phrase"])
        self.quantize.currentTextChanged.connect(self.quantize_changed.emit)
        lay.addWidget(self.quantize)
        lay.addStretch()
        self.set_scenes({})

    def set_scenes(self, scenes: dict):
        self.names = {i: sc.get("name", "") for i, sc in scenes.items()}
        for i, b in enumerate(self.buttons):
            name = self.names.get(i)
            b.setText(f"{i + 1} {name or '–'}")
            b.setEnabled(True)
            b.setStyleSheet("" if i in self.names else "color: #666")

    def set_pending(self, pending: bool):
        self.pending_label.setText(f"● next {self.quantize.currentText()}…" if pending else "")

    def _rename(self, i):
        if i not in self.names:
            return
        name, ok = QInputDialog.getText(self, "Scene name", f"Name for scene {i + 1}:", text=self.names[i])
        if ok:
            self.rename.emit(i, name)
