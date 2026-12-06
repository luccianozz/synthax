from pathlib import Path

from hybrid.sonic_pi_cmd import SonicPiCommand, read_port_and_token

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


def test_run_code_sends_token_and_code(tmp_path):
    p = tmp_path / "gui.log"
    p.write_text(boot(33737, 99))
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((port, addr, args)))
    assert c.run_code("play 60") is True
    assert sent == [(33737, "/run-code", [99, "play 60"])]
    assert c.stop_all() is True and sent[-1] == (33737, "/stop-all-jobs", [99])


def test_run_file_sends_file_text(tmp_path):
    p = tmp_path / "gui.log"
    p.write_text(boot(33737, 99))
    song = tmp_path / "s.rb"
    song.write_text("song :s\n")
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((addr, args)))
    assert c.run_file(song) is True and sent[-1] == ("/run-code", [99, "song :s\n"])


def test_send_error_returns_false(tmp_path):
    p = tmp_path / "gui.log"
    p.write_text(boot(33737, 99))

    def boom(*a):
        raise OSError("no route")
    assert SonicPiCommand(gui_log=p, send=boom).run_code("x") is False


def test_record_stop_creates_dir_and_saves(tmp_path):            # Review Focus 5
    p = tmp_path / "gui.log"
    p.write_text(boot(33737, 99))
    sent = []
    c = SonicPiCommand(gui_log=p, send=lambda port, addr, args: sent.append((addr, args)))
    assert c.record_start() is True and sent[-1][1][1] == "recording_start"
    path = tmp_path / "sets" / "x.wav"
    assert c.record_stop(path) is True
    assert path.parent.is_dir() and f'recording_save "{path}"' in sent[-1][1][1]
