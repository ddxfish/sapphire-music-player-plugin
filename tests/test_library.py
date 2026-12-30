"""The songs: what a scan reads, what a search finds, the playlists."""
from conftest import tone


def titles(hits):
    return [t['title'] for t in hits]


def test_a_scan_reads_every_song_and_names_it_from_its_file(lib):
    assert lib.count() == 5
    song = lib.find('ruca')[0]
    assert song['title'] == 'Waiting for My Ruca' and song['album'] == '40oz to Freedom' and round(song['dur']) == 2


def test_every_word_must_fit_and_accents_and_case_do_not_matter(lib):
    assert titles(lib.find('SMOKE joints')) == ['Smoke Two Joints']
    assert lib.find('smoke 1977') == []


def test_words_no_tag_has_are_dropped_when_nothing_fits_with_them(lib):
    assert titles(lib.find('play some smoke two joints')) == ['Smoke Two Joints']
    assert lib.find('zzz by nobody') == []


def test_a_song_whose_title_is_the_query_comes_first(lib):
    assert titles(lib.find('1977'))[0] == '1977'
    assert titles(lib.find('40oz to freedom'))[0] == '40oz to Freedom'


def test_the_word_album_gives_the_album_from_its_first_song(lib):
    assert titles(lib.find('the album 40oz to freedom')) == ['Waiting for My Ruca', '40oz to Freedom', 'Smoke Two Joints']


def test_a_second_scan_reads_only_what_changed(lib, monkeypatch):
    read = []
    real = lib._read
    monkeypatch.setattr(lib, '_read', lambda src: read.append(src) or real(src))
    lib.scan()
    assert read == []
    root = lib.sources()[0]['path']
    from pathlib import Path
    tone(Path(root) / 'New' / '01 - Fresh.wav')
    (Path(root) / 'Ana Tijoux' / '1977' / '01 - Intro.wav').unlink()
    lib.scan()
    assert len(read) == 1 and lib.count() == 5 and lib.find('fresh') and not lib.find('intro')


def test_a_source_that_cannot_be_read_keeps_its_songs(lib, monkeypatch):
    def gone(src):
        raise OSError('the NAS did not answer')
        yield
    monkeypatch.setattr(lib, '_walk', gone)
    lib.scan()
    assert lib.count() == 5 and 'did not answer' in lib.state()['sources'][0]['why']


def test_a_removed_source_takes_its_songs_with_it(lib):
    assert lib.remove_source('home') is True
    assert lib.count() == 0 and lib.sources() == []


def test_a_song_is_only_opened_inside_its_source(lib, tmp_path):
    import pytest
    song = dict(lib.find('ruca')[0], rel='../../outside.wav')
    with pytest.raises(FileNotFoundError):
        lib.opener(song)


def test_a_playlist_is_found_by_its_name_and_keeps_its_order(lib):
    ids = [lib.find('1977')[0]['id'], lib.find('ruca')[0]['id']]
    lib.save_playlist('Morning  mix', ids)
    assert lib.playlists() == ['Morning mix']
    assert titles(lib.find('morning mix')) == ['1977', 'Waiting for My Ruca']
    assert titles(lib.find('the morning mix playlist')) == ['1977', 'Waiting for My Ruca']
    assert lib.delete_playlist('Morning mix') and lib.playlists() == []


def test_a_folder_that_is_not_one_is_refused(lib, tmp_path):
    import pytest
    with pytest.raises(ValueError):
        lib.add_source(str(tmp_path / 'nope'))
    with pytest.raises(ValueError):
        lib.add_source(lib.sources()[0]['path'])      # already there


# ── what the scouts found (2026-12-30) ──

def test_songs_in_any_script_are_found(lib):
    import os
    from pathlib import Path
    root = Path(lib.sources()[0]['path'])
    tone(root / 'Кино' / 'Группа крови' / '01 - Группа крови.wav')
    tone(root / 'Mix' / "01 - Don't Stop.wav")
    lib.scan()
    assert titles(lib.find('кино')) == ['Группа крови'] and titles(lib.find('ГРУППА')) == ['Группа крови']
    assert titles(lib.find('dont stop')) == ["Don't Stop"] and titles(lib.find("don't")) == ["Don't Stop"]


def test_a_file_name_that_is_not_text_is_left_out_and_the_rest_is_read(lib):
    import os
    import sys
    import pytest
    if sys.platform == 'win32':
        pytest.skip('a file name of raw bytes is a thing of other systems')
    root = lib.sources()[0]['path']
    bad = os.path.join(os.fsencode(root), b'Ana Tijoux', b'1977', b'02 - caf\xe9.wav')
    try:
        with open(os.path.join(os.fsencode(root), b'Ana Tijoux', b'1977', b'03 - 1977.wav'), 'rb') as f:
            data = f.read()
        with open(bad, 'wb') as f:
            f.write(data)
    except OSError:
        pytest.skip('this file system takes no such name')
    tone(__import__('pathlib').Path(root) / 'Zed' / '01 - Last.wav')
    lib.scan()
    assert not lib.state()['sources'][0]['why'] and lib.find('last') and lib.count() == 6


def test_a_folder_that_is_empty_right_now_keeps_its_songs(lib, monkeypatch):
    monkeypatch.setattr(lib, '_walk', lambda src: iter(()))      # a drive that is not mounted is an empty folder
    lib.scan()
    assert lib.count() == 5 and 'kept' in lib.state()['sources'][0]['why']


def test_a_scan_asked_for_while_one_runs_runs_after_it(lib, monkeypatch):
    import threading
    started, go, runs = threading.Event(), threading.Event(), []
    real = lib._walk

    def slow(src):
        runs.append(1)
        started.set()
        go.wait(3)
        yield from real(src)
    monkeypatch.setattr(lib, '_walk', slow)
    t = threading.Thread(target=lib.scan)
    t.start()
    assert started.wait(3)
    assert lib.scan() is False                       # one runs: this one is remembered
    go.set()
    t.join(3)
    from conftest import until
    assert until(lambda: len(runs) == 2 and not lib.state()['scanning'])


def test_closing_ends_a_scan_that_runs(lib, monkeypatch):
    import threading
    started = threading.Event()

    def forever(src):
        while True:
            started.set()
            yield 'x/y.wav', 1, 1
    monkeypatch.setattr(lib, '_walk', forever)
    monkeypatch.setattr(lib, '_read', lambda src: {})
    t = threading.Thread(target=lib.scan)
    t.start()
    assert started.wait(3)
    lib.close()
    t.join(5)
    assert not t.is_alive()


def test_a_cover_that_leads_out_of_the_source_is_not_one(lib, tmp_path):
    import sys
    import pytest
    from pathlib import Path
    song = lib.find('1977')[0]
    folder = Path(lib.sources()[0]['path']) / 'Ana Tijoux' / '1977'
    secret = tmp_path / 'secret.jpg'
    secret.write_bytes(b'x' * 10)
    if sys.platform == 'win32':
        pytest.skip('links need rights there')
    (folder / 'cover.jpg').symlink_to(secret)
    assert lib.cover(song) is None
    (folder / 'AlbumArtSmall.jpg').write_bytes(b'x' * 10)
    (folder / 'Folder.jpg').write_bytes(b'x' * 500)
    assert lib.cover(song).name == 'Folder.jpg'      # the bigger of the pictures named as the cover


def test_what_may_be_a_source(lib, tmp_path, monkeypatch):
    import pytest
    from pathlib import Path
    more = tmp_path / 'more'
    more.mkdir()
    assert lib.add_source(f'"{more}"')['path'] == str(more)      # a path copied with its quotes
    with pytest.raises(ValueError, match='whole machine'):
        lib.add_source(Path(more.anchor or '/').as_posix())
    monkeypatch.setattr(lib, '_refused', lambda: 'Folders of the machine are not available on hosted Sapphire.')
    with pytest.raises(ValueError, match='hosted'):
        lib.add_source(str(tmp_path))


def test_a_removed_source_leaves_no_trace_in_a_playlist(lib):
    lib.save_playlist('Mix', [lib.find('1977')[0]['id']])
    lib.remove_source('home')
    with lib._lock:
        assert lib._conn().execute('SELECT COUNT(*) FROM playlist_songs').fetchone()[0] == 0


def test_a_playlist_name_with_a_slash_is_refused(lib):
    import pytest
    with pytest.raises(ValueError):
        lib.save_playlist('a/b', [lib.find('1977')[0]['id']])


def test_the_album_asked_for_by_a_name_with_small_words_in_it(lib):
    from pathlib import Path
    root = Path(lib.sources()[0]['path'])
    tone(root / 'X' / 'The Dark Side of the Moon' / '01 - Speak to Me.wav')
    tone(root / 'X' / 'The Dark Side of the Moon' / '02 - Breathe.wav')
    lib.scan()
    assert titles(lib.find('the album the dark side of the moon')) == ['Speak to Me', 'Breathe']
