"""Song browser and recorder: runs songs in Sonic Pi, stops it, records the set."""
import re
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

SETS_DIR = Path.home() / "DJMusic" / "sets"
SONG_NAME_RE = re.compile(r"^\s*song\s+:(\w+)", re.M)
PATH_ROLE, SONG_ROLE = 256, 257


def song_name(path):
    """The `song :name` a file declares (what Sonic Pi reports as /hub/song), or None."""
    try:
        m = SONG_NAME_RE.search(Path(path).read_text(errors="replace"))
    except OSError:
        return None
    return m.group(1) if m else None


class SongsPanel(QWidget):
    run = Signal(str)      # path of the song to run

    def __init__(self, songs, command=None, sets_dir: Path = SETS_DIR):
        super().__init__()
        self.command = command          # SonicPiCommand; looked up at call time
        self.sets_dir = Path(sets_dir)
        self._rec_started = None
        self.song_list = QListWidget()
        for label, path in songs:
            item = QListWidgetItem(label)
            item.setData(PATH_ROLE, str(path))
            item.setData(SONG_ROLE, song_name(path))
            self.song_list.addItem(item)
        self.song_list.itemDoubleClicked.connect(lambda item: self.run.emit(item.data(PATH_ROLE)))
        self.run_button = QPushButton("Run")
        self.run_button.clicked.connect(self._run_selected)
        self.stop_button = QPushButton("Stop all")
        self.stop_button.clicked.connect(self._stop)
        self.record_button = QPushButton("● Record")
        self.record_button.setCheckable(True)
        self.record_button.clicked.connect(self._record)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.run.connect(self._run_path)
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>SONGS</b>"))
        lay.addWidget(self.song_list)
        row = QHBoxLayout()
        row.addWidget(self.run_button)
        row.addWidget(self.stop_button)
        lay.addLayout(row)
        lay.addWidget(self.record_button)
        lay.addWidget(self.status)
        self.setMinimumWidth(150)
        self.setMaximumWidth(230)

    def set_current(self, song):
        for i in range(self.song_list.count()):
            item = self.song_list.item(i)
            item.setSelected(song is not None and song in (item.data(SONG_ROLE), item.text(), Path(item.data(PATH_ROLE)).stem))

    def set_status(self, text: str):
        self.status.setText(text)

    # ---- actions ---------------------------------------------------------

    def _run_selected(self):
        item = self.song_list.currentItem()
        if item:
            self.run.emit(item.data(PATH_ROLE))

    def _run_path(self, path):
        ok = bool(self.command) and self.command.run_file(path)
        self.set_status(f"running {Path(path).name}" if ok else "Sonic Pi not reachable")

    def _stop(self):
        ok = bool(self.command) and self.command.stop_all()
        self.set_status("stopped" if ok else "Sonic Pi not reachable")

    def _record(self, checked):
        if checked:
            if not self.command or not self.command.reachable():
                self.record_button.setChecked(False)
                self.set_status("Sonic Pi not reachable")
            elif self.command.record_start():
                self._rec_started = time.monotonic()
                self._clock.start()
                self.record_button.setText("■ Stop 0:00")
                self.set_status("recording Sonic Pi")
            else:
                self.record_button.setChecked(False)
                self.set_status("could not start recording")
            return
        # stop: always try, whatever the reachability probe says right now
        path = self.sets_dir / (datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".wav")
        self._clock.stop()
        self.record_button.setText("● Record")
        if self.command and self.command.record_stop(path):
            self.set_status(f"saved {path}")
        else:
            self.record_button.setChecked(True)      # keep it armed so Stop can be retried
            self.record_button.setText("■ Stop (retry)")
            self.set_status("could not save the recording")

    def _tick(self):
        s = int(time.monotonic() - (self._rec_started or 0))
        self.record_button.setText(f"■ Stop {s // 60}:{s % 60:02d}")
