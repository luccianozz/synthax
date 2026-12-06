import socket
from pathlib import Path

import pytest

from hybrid.sonic_pi_cmd import SonicPiCommand, read_port_and_token


@pytest.fixture
def live_log(tmp_path):
    """A gui.log naming a port that something really listens on (us)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    p = tmp_path / "gui.log"
    p.write_text(boot(port, 99))
    yield p, port
    sock.close()

BOOT = """[21:53:13.450] [API] [INFO ] : daemon_stdout: {a}
[21:53:13.450] [API] [INFO ] : daemon_stdout: {b}
[21:53:13.450] [API] [INFO ] : daemon_stdout: {spider}
[21:53:13.450] [API] [INFO ] : daemon_stdout: {c}
[21:53:13.450] [API] [INFO ] : daemon_stdout: 4560
[21:53:13.450] [API] [INFO ] : daemon_stdout: {token}
"""


def boot(spider, token):
    return BOOT.format(a=1, b=2, c=3, spider=spider, token=token)


def test_read_port_and_token_takes_last_boot(tmp_path):
    p = tmp_path / "gui.log"
    p.write_text("junk\n" + boot(33737, -587363145) + "more\n" + boot(34001, 42))
    assert read_port_and_token(p) == (34001, 42)


def test_missing_or_unparseable_log_is_unreachable(tmp_path):     # Review Focus 4
    c = SonicPiCommand(gui_log=tmp_path / "none.log", send=lambda *a: None)
    assert not c.reachable() and c.run_code("x") is False
    (tmp_path / "bad.log").write_text("nothing useful\n")
    assert SonicPiCommand(gui_log=tmp_path / "bad.log", send=lambda *a: None).reachable() is False


def test_run_code_sends_token_and_code(live_log):
    p, port = live_log
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((port, addr, args)))
    assert c.run_code("play 60") is True
    assert sent == [(port, "/run-code", [99, "play 60"])]
    assert c.stop_all() is True and sent[-1] == (port, "/stop-all-jobs", [99])


def test_run_file_runs_by_path(live_log, tmp_path):
    # by path, not by text: a UDP datagram holds ~9 KB on macOS, songs are often bigger
    p, port = live_log
    song = tmp_path / "s.rb"
    song.write_text("song :s\n")
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((addr, args)))
    assert c.run_file(song) is True and sent[-1] == ("/run-code", [99, f"run_file '{song}'"])
    assert c.run_file(tmp_path / "missing.rb") is False


def test_send_error_returns_false(live_log):
    p, port = live_log

    def boom(*a):
        raise OSError("no route")
    assert SonicPiCommand(gui_log=p, send=boom).run_code("x") is False


def test_record_stop_creates_dir_and_saves(live_log, tmp_path):   # Review Focus 5
    p, port = live_log
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((addr, args)))
    assert c.record_start() is True and sent[-1][1][1] == "recording_start"
    path = tmp_path / "sets" / "x.wav"
    assert c.record_stop(path) is True
    assert path.parent.is_dir() and f"recording_save '{path}'" in sent[-1][1][1]


def test_unreachable_when_nothing_listens_on_the_port(tmp_path):    # review #3
    import socket
    p = tmp_path / "gui.log"
    p.write_text(boot(33999, 99))
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda *a: sent.append(a))
    assert c.reachable() is False and c.run_code("x") is False and sent == []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 33999))                            # something listens now
    try:
        assert c.reachable() is True and c.run_code("x") is True
    finally:
        s.close()


def test_record_stop_mkdir_failure_still_stops_recording(live_log, tmp_path):   # review #4
    p, port = live_log
    blocker = tmp_path / "sets"
    blocker.write_text("not a dir")
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append(args[1]))
    assert c.record_stop(blocker / "x.wav") is False
    assert sent == ["recording_stop"]


def test_paths_are_quoted_for_ruby(live_log, tmp_path):   # review M-1
    p, port = live_log
    song = tmp_path / "it's #{x}.rb"
    song.write_text("song :s\n")
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((addr, args)))
    assert c.run_file(song) is True
    assert sent[-1][1][1] == f"run_file '{str(song).replace(chr(39), chr(92) + chr(39))}'"
