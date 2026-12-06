from hybrid.songs import list_songs


def test_list_songs_labels_and_skips_empty(tmp_path):
    rb = tmp_path / "songs"
    rb.mkdir()
    (rb / "deep_minimal.rb").write_text("song :deep_minimal\n")
    (rb / "empty.rb").write_text("")
    store = tmp_path / "store"
    store.mkdir()
    (store / "workspace_three.spi").write_text("use_bpm 130\n")
    (store / "workspace_zero.spi").write_text("   \n")
    (store / "cached_samples").mkdir()
    songs = list_songs([rb, store, tmp_path / "missing"])
    assert songs == [("Sonic Pi buffer 3", store / "workspace_three.spi"), ("deep_minimal", rb / "deep_minimal.rb")]
