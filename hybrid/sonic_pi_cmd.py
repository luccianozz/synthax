"""Drive Sonic Pi through its own command port: run code, stop, record.

The spider port and the token change on every Sonic Pi boot; both are read
from gui.log on each use, so a restarted Sonic Pi keeps working.
"""
import re
import socket
from pathlib import Path

from pythonosc.udp_client import SimpleUDPClient

GUI_LOG = Path.home() / ".sonic-pi" / "log" / "gui.log"
DAEMON_RE = re.compile(r"daemon_stdout: (-?\d+)")
# daemon_stdout prints, per boot: daemon port, gui port, spider port, ..., osc cues port, token
SPIDER_INDEX, TOKEN_INDEX, VALUES_PER_BOOT = 2, 5, 6


def read_port_and_token(gui_log: Path):
    try:
        values = DAEMON_RE.findall(Path(gui_log).read_text(errors="replace"))
    except OSError:
        return None
    if len(values) < VALUES_PER_BOOT:
        return None
    last = values[-VALUES_PER_BOOT:]
    return int(last[SPIDER_INDEX]), int(last[TOKEN_INDEX])


def ruby_str(path) -> str:
    """A path as a Ruby single-quoted literal: no interpolation, quotes escaped."""
    return "'" + str(path).replace("\\", "\\\\").replace("'", "\\'") + "'"


class SonicPiCommand:
    def __init__(self, gui_log: Path = GUI_LOG, send=None):
        self.gui_log = Path(gui_log)
        self._send = send or self._udp_send    # (port, address, args) -> None

    @staticmethod
    def _udp_send(port, addr, args):
        SimpleUDPClient("127.0.0.1", port).send_message(addr, args)

    def _target(self):
        """(port, token) of a Sonic Pi that is actually listening, else None.

        A UDP send to a closed port never fails, so gui.log alone would make the
        window claim success after Sonic Pi quit: if we can bind the spider port
        ourselves, nobody is listening there.
        """
        pt = read_port_and_token(self.gui_log)
        if not pt:
            return None
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.bind(("127.0.0.1", pt[0]))
            return None
        except OSError:
            return pt
        finally:
            probe.close()

    def reachable(self) -> bool:
        return self._target() is not None

    def _cmd(self, addr, args) -> bool:
        pt = self._target()
        if not pt:
            return False
        port, token = pt
        try:
            self._send(port, addr, [token, *args])
        except Exception:
            return False
        return True

    def run_code(self, code: str) -> bool:
        return self._cmd("/run-code", [code])

    def run_file(self, path) -> bool:
        path = Path(path)
        if not path.is_file():
            return False
        return self.run_code(f"run_file {ruby_str(path)}")   # by path: a UDP datagram holds ~9 KB on macOS

    def stop_all(self) -> bool:
        return self._cmd("/stop-all-jobs", [])

    def record_start(self) -> bool:
        return self.run_code("recording_start")

    def record_stop(self, path) -> bool:
        path = Path(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.run_code("recording_stop")     # don't leave Sonic Pi recording forever
            return False
        return self.run_code(f"recording_stop; recording_save {ruby_str(path)}")
