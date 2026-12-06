from hybrid.sonic_pi_log import SonicPiLog

ERR1 = "[23:28:00.093] [ruby-error] Exception job=31 line=13: Runtime Error A function was given the wrong arguments\n"
ERR2 = "[23:40:35.659] [ruby-error] Exception job=32 line=-1: Runtime Error Unable to normalise argument\n"


def test_poll_returns_new_error_once(tmp_path):
    p = tmp_path / "spider.log"
    p.write_text(ERR1)
    log = SonicPiLog(p)
    assert log.poll() == "A function was given the wrong arguments"
    assert log.poll() is None
    p.write_text(p.read_text() + "[23:30:00.000] Spider - HEAP: live=1\n" + ERR2)
    assert log.poll() == "Unable to normalise argument"


def test_only_errors_after_first_poll_count(tmp_path):
    p = tmp_path / "spider.log"
    p.write_text(ERR1)
    log = SonicPiLog(p, from_start=False)
    assert log.poll() is None                 # old errors are history
    p.write_text(p.read_text() + ERR2)
    assert log.poll() == "Unable to normalise argument"


def test_missing_and_rotated_file(tmp_path):     # Review Focus 5
    p = tmp_path / "none.log"
    log = SonicPiLog(p)
    assert log.poll() is None
    p.write_text("x" * 100 + "\n")
    assert log.poll() is None
    p.write_text("[0] [ruby-error] Exception job=1 line=1: Runtime Error short\n")   # shorter: rotated
    assert log.poll() == "short"


def test_partial_line_waits(tmp_path):
    p = tmp_path / "spider.log"
    p.write_text("[0] [ruby-error] Exception job=1 line=1: Runtime Error half")
    log = SonicPiLog(p)
    assert log.poll() is None
    p.write_text(p.read_text() + " done\n")
    assert log.poll() == "half done"
