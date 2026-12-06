"""Inspector panel: every configuration the code is using, live."""
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from hybrid.inspector import OTHER

FLASH_MS = 300


def fmt_value(v):
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, list):
        return "[" + " ".join(fmt_value(x) for x in v) + "]"
    return str(v)


def fmt_opts(opts):
    return "  ".join(f"{k} {fmt_value(v)}" for k, v in opts.items())


class InspectorPanel(QScrollArea):
    set_edited = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setMinimumWidth(200)
        self.setMaximumWidth(380)
        self._body = QWidget()
        self._lay = QVBoxLayout(self._body)
        self._lay.addStretch()
        self.setWidget(self._body)
        self.edits: dict[str, QLineEdit] = {}
        self._rows: dict[str, QLabel] = {}      # line key -> label
        self._texts: dict[str, str] = {}
        self._flash_until: dict[str, QTimer] = {}

    # ---- building ---------------------------------------------------------

    def update_from(self, state):
        lines = [("SONG", "SONG", True)]
        for key in sorted(state.sets):
            lines.append((f"set:{key}", key, False))
        for name, info in state.strips.items():
            lines.append((f"strip:{name}", name, True))
            for (kind, call), opts in info.calls.items():
                lines.append((f"{name}/{kind}/{call}", f"{kind} :{call}  {fmt_opts(opts)}", False))
            for fx, opts in info.fx.items():
                lines.append((f"{name}/fx/{fx}", f"fx :{fx}  {fmt_opts(opts)}", False))
            for key, value in info.ticks.items():
                lines.append((f"{name}/tick/{key}", f"tick :{key} {value}", False))
        wanted = [k for k, _, _ in lines]
        for k in list(self._rows):
            if k not in wanted:
                t = self._flash_until.pop(k, None)
                if t:
                    t.stop()
                w = self._rows.pop(k).parentWidget()
                w.setParent(None)
                self._texts.pop(k, None)
                self.edits.pop(k.removeprefix("set:"), None)
        for i, (key, text, header) in enumerate(lines):
            if key not in self._rows:
                self._add_row(i, key, text, header, state)
            else:
                self._lay.insertWidget(i, self._rows[key].parentWidget())   # strips can come back in another order
            label = self._rows[key]
            if key.startswith("set:"):
                edit = self.edits[key.removeprefix("set:")]
                new = fmt_value(state.sets[key.removeprefix("set:")])
                if not edit.hasFocus() and edit.text() != new:
                    edit.setText(new)
                    self._flash(key)
            elif self._texts.get(key) != text:
                label.setText(f"<b>{text}</b>" if header else text)
                if key in self._texts:
                    self._flash(key)
                self._texts[key] = text

    def _add_row(self, index, key, text, header, state):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(4 if header else 12, 1, 4, 1)
        label = QLabel(f"<b>{text}</b>" if header else text)
        label.setWordWrap(True)                 # long option lists wrap instead of being cut off
        lay.addWidget(label, 1)
        if key.startswith("set:"):
            name = key.removeprefix("set:")
            edit = QLineEdit(fmt_value(state.sets[name]))
            edit.setFixedWidth(70)
            edit.editingFinished.connect(lambda n=name, e=edit: self.set_edited.emit(n, e.text()) if e.isModified() else None)
            lay.addWidget(edit)
            self.edits[name] = edit
        lay.addStretch()
        self._lay.insertWidget(index, row)
        self._rows[key] = label
        self._texts[key] = text if not key.startswith("set:") else None

    def _flash(self, key):
        label = self._rows[key]
        label.setStyleSheet("background: #5d4037")
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(lambda: (label.setStyleSheet(""), self._flash_until.pop(key, None)))
        t.start(FLASH_MS)
        self._flash_until[key] = t

    # ---- for tests --------------------------------------------------------

    def visible_lines(self):
        out = []
        for i in range(self._lay.count()):
            w = self._lay.itemAt(i).widget()
            if w:
                label = w.findChild(QLabel)
                edit = w.findChild(QLineEdit)
                out.append(label.text().replace("<b>", "").replace("</b>", "") + (f" = {edit.text()}" if edit else ""))
        return out

    def flashing(self) -> bool:
        return bool(self._flash_until)
