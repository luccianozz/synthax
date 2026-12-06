"""Tail Sonic Pi's spider.log for runtime errors, so the window can show them."""
import re
from pathlib import Path

DEFAULT_PATH = Path.home() / ".sonic-pi" / "log" / "spider.log"
ERROR_RE = re.compile(r"\[ruby-error\] Exception job=-?\d+ line=-?\d+: (?:Runtime Error )?(.*)")


class SonicPiLog:
    def __init__(self, path: Path = DEFAULT_PATH, from_start: bool = True):
        self.path = Path(path)
        self._pos = 0 if from_start else self._size()
        self._buf = ""

    def _size(self):
        try:
            return self.path.stat().st_size
        except OSError:
            return 0

    def poll(self):
        """The newest error message that appeared since the last poll, or None."""
        try:
            size = self.path.stat().st_size
            if size < self._pos:            # rotated or truncated: start over
                self._pos, self._buf = 0, ""
            with self.path.open("rb") as f:
                f.seek(self._pos)
                chunk = f.read()
            self._pos += len(chunk)
        except OSError:
            return None
        self._buf += chunk.decode("utf-8", "replace")
        lines = self._buf.split("\n")
        self._buf = lines.pop()             # keep a partial last line for next time
        found = [m.group(1) for ln in lines if (m := ERROR_RE.search(ln))]
        return found[-1] if found else None
