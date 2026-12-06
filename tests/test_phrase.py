from hybrid.phrase import PhraseCounter


def test_phrase_positions():
    p = PhraseCounter()
    assert p.position(12) == (13, 3)
    assert p.position(15) == (16, 0)
    assert p.position(16) == (1, 15)
    p.mark_start(5)
    assert p.position(5) == (1, 15)
    assert p.position(4) == (16, 0)      # before the mark wraps


def test_unmarked_and_nearest_bar():
    p = PhraseCounter()
    assert p.start_bar is None and p.song_bar(12) is None
    p.mark_nearest(43.8)          # 0.2 beat before bar 11 (beat 44) -> bar 11
    assert p.start_bar == 11 and p.song_bar(11) == 1 and p.song_bar(27) == 17
    p.mark_nearest(44.9)          # 0.9 into bar 11 -> still bar 11
    assert p.start_bar == 11
    p.adopt(song_bar=5, link_bar=30)
    assert p.start_bar == 26
    assert p.position(30) == (5, 11)   # phrase maths follow the mark
    p.adopt(song_bar=4.25, link_bar=12.25)    # positions in bars, fractions cancel
    assert p.start_bar == 9


def test_jump_makes_next_bar_line_the_target():                   # M15
    p = PhraseCounter(); p.jump(48.5, 95)        # link bar 12 now; next bar line = bar 13
    assert p.song_bar(13) == 95 and p.marked is True
    p.jump(48.5, -3)
    assert p.song_bar(13) == 1                  # clamped


def test_jump_late_in_a_bar_targets_the_line_after():              # M15 review I1
    p = PhraseCounter(); p.jump(47.6, 113, lead_beats=1.5)  # 3.6 beats into link bar 11: bar 12's line is too close
    assert p.song_bar(13) == 113
    p.jump(44.5, 113, lead_beats=1.5)                       # early in bar 11: the next line (12) is fine
    assert p.song_bar(12) == 113
