from hybrid.phrase import PhraseCounter


def test_phrase_positions():
    p = PhraseCounter()
    assert p.position(12) == (13, 3)
    assert p.position(15) == (16, 0)
    assert p.position(16) == (1, 15)
    p.mark_start(5)
    assert p.position(5) == (1, 15)
    assert p.position(4) == (16, 0)      # before the mark wraps
