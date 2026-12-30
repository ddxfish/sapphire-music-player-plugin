"""The player: one queue, one place, one speaker. A fake speaker takes the sound and says what it heard."""
import music_player
from conftest import until


def songs(lib, words):
    return lib.find(words)


def test_play_takes_the_speaker_and_plays_the_queue_to_its_end(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    assert until(lambda: player.status()['ended'])
    door = speakers['kitchen']
    assert door.log[0] == ('open', 'music') and round(door.written) == 6
    s = player.status()
    assert s['paused'] and s['index'] == 2 and s['on'] == 'kitchen'


def test_a_pause_keeps_the_place_the_speaker_heard(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = 3.5                                 # it holds the writer in the second song
    assert until(lambda: door.written >= 3.0)
    door.heard = 2.5                                 # the first song is 2 s long: half a second into the second
    assert player.pause() is True
    s = player.status()
    assert s['paused'] and s['index'] == 1 and abs(s['t'] - 0.5) < 0.1
    assert until(lambda: ('clear',) in door.log)
    assert player.pause() is False                   # paused already


def test_play_with_nothing_new_goes_on_from_the_pause(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = 1.0
    assert until(lambda: door.written >= 1.0)
    door.heard = 1.0
    player.pause()
    door.limit = 1e9
    player.play()
    assert until(lambda: player.status()['ended'])
    assert round(door.written) == 5                  # the last second of the first song, then two whole songs


def test_next_and_back(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = 0.5
    assert until(lambda: door.written >= 0.5)
    player.skip(1)
    assert player.status()['index'] == 1
    player.skip(-1)                                  # nothing heard of the second song yet: the song before
    assert player.status()['index'] == 0
    assert until(lambda: player.marks and door.written >= 0.5)      # the stream began again, from the first song
    door.heard = 0.5
    player.seek('+1.4')
    assert abs(player.status()['t'] - 1.9) < 0.1
    player.skip(1)
    player.skip(1)
    player.skip(1)                                   # past the last song: the queue is over
    assert player.status()['ended'] and player.status()['paused']


def test_a_stop_from_the_device_pauses_and_stays_paused(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = 1.0
    assert until(lambda: door.written >= 1.0)
    assert door.stopped() is True                    # the wake word over the music, as the door says it
    assert player.status()['paused']
    assert door.stopped() is False                   # nothing of ours was going
    assert not until(lambda: not player.status()['paused'], 0.3)


def test_stop_gives_the_speaker_back_and_empties_the_queue(player, lib, speakers):
    player.play(songs(lib, '1977'), on='kitchen')
    door = speakers['kitchen']
    player.stop()
    assert door.log[-1] == ('close',) and player.status()['queue'] == [] and player.status()['on'] is None


def test_the_music_moves_to_another_speaker_from_where_it_is(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = 3.5
    assert until(lambda: door.written >= 3.0)
    door.heard = 2.5
    player.play(on='bedroom')
    assert until(lambda: 'bedroom' in speakers and player.status()['ended'])
    assert door.log[-1] == ('close',)
    assert round(speakers['bedroom'].written, 1) == 3.5      # the rest of the second song, and the third


def test_a_speaker_that_cannot_be_taken_is_said(player, lib, speakers, monkeypatch):
    from core.devices import sound

    class Busy:
        id, rate, channels = 'kitchen', 16000, 1

        def open(self, *a, **k):
            raise RuntimeError('kitchen is in use by movie-night')

        def cut(self):
            pass
    monkeypatch.setattr(sound, 'door', lambda d: Busy())
    player.play(songs(lib, '1977'), on='kitchen')
    assert until(lambda: 'movie-night' in player.status()['error'])
    assert player.status()['paused'] and player.status()['on'] is None


def test_a_browser_plays_it_and_says_where_it_is(player, lib):
    player.play(songs(lib, 'the album 40oz to freedom'), on=music_player.BROWSER)
    s = player.status()
    assert s['remote'] and s['on'] == 'browser' and not player.started()
    first = s['track']['id']
    assert player.beat('tab-a', '', playing=False)['tab'] == 'tab-a' and not player.started()    # a page is there; nothing plays yet
    assert player.beat('tab-a', first, 0.1)['heard'] and player.started()                         # it says it plays
    assert player.beat('tab-b', first, 1.0)['tab'] == 'tab-a'            # another page has it
    assert abs(player.beat('tab-a', first, 1.5)['t'] - 1.5) < 0.2
    assert player.beat('tab-a', first, 2.0, ended=True)['index'] == 1    # its song ended: the next one
    player.pause()
    assert player.beat('tab-a', first, 0.0)['paused']


def test_the_wake_word_here_pauses_music_in_a_browser_only(lib, speakers, monkeypatch):
    p = music_player.player()
    monkeypatch.setattr(p, '_told', lambda: None)
    try:
        p.play(songs(lib, '1977'), on='kitchen')
        assert not music_player.heard_here()         # a board's music has its own stop
        p.play(on=music_player.BROWSER)
        assert music_player.heard_here() and p.status()['paused']
    finally:
        p.stop()


def test_a_tap_on_a_boards_places(player, lib, speakers):
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = 0.5
    assert until(lambda: door.written >= 0.5)
    door.pressed('top-left')
    assert player.status()['index'] == 1
    door.pressed('top-right')
    assert ('volume', 'up') in door.log
    door.pressed('bottom')
    assert player.status()['paused']
    door.pressed('top')
    assert player.status()['queue'] == []


# ── the queue is the playlist: it is changed while it plays ──

def titles(player):
    return [q['title'] for q in player.status()['queue']]


def holding(player, lib, speakers, at=0.5):
    """The album playing on the kitchen speaker, held `at` seconds into its first song."""
    player.play(songs(lib, 'the album 40oz to freedom'), on='kitchen')
    door = speakers['kitchen']
    door.limit = at
    assert until(lambda: door.written >= at)
    door.heard = at
    return door


def test_a_song_after_the_one_playing_is_taken_out_and_the_music_plays_on(player, lib, speakers):
    door = holding(player, lib, speakers)
    clears = door.log.count(('clear',))
    assert player.remove(2) is True
    assert titles(player) == ['Waiting for My Ruca', '40oz to Freedom']
    s = player.status()
    assert s['index'] == 0 and not s['paused'] and abs(s['t'] - 0.5) < 0.1
    assert door.log.count(('clear',)) == clears      # nothing was dropped: the stream was not begun again
    door.limit = 1e9
    assert until(lambda: player.status()['ended'])
    assert round(door.written) == 4                  # two songs were played, not three


def test_taking_out_the_song_that_plays_plays_the_next(player, lib, speakers):
    door = holding(player, lib, speakers)
    player.remove(0)
    assert titles(player) == ['40oz to Freedom', 'Smoke Two Joints']
    assert until(lambda: player.marks and door.written >= 0.5)
    s = player.status()
    assert s['index'] == 0 and s['track']['title'] == '40oz to Freedom' and not s['paused']


def test_taking_out_a_song_before_the_one_playing_keeps_the_place(player, lib, speakers):
    door = holding(player, lib, speakers, at=2.5)    # half a second into the second song
    player.remove(0)
    s = player.status()
    assert s['track']['title'] == '40oz to Freedom' and s['index'] == 0 and abs(s['t'] - 0.5) < 0.1


def test_taking_out_the_last_song_left_ends_the_music(player, lib, speakers):
    player.play(songs(lib, '1977')[:1], on='kitchen')
    door = speakers['kitchen']
    player.remove(0)
    assert player.status()['queue'] == [] and door.log[-1] == ('close',)
    assert player.remove(5) is False


def test_a_shuffle_keeps_the_song_that_plays_first_and_the_music_going(player, lib, speakers):
    door = holding(player, lib, speakers, at=2.5)
    clears = door.log.count(('clear',))
    player.shuffle()
    s = player.status()
    assert titles(player)[0] == '40oz to Freedom' and sorted(titles(player)) == sorted(['Waiting for My Ruca', '40oz to Freedom', 'Smoke Two Joints'])
    assert s['index'] == 0 and abs(s['t'] - 0.5) < 0.1 and door.log.count(('clear',)) == clears
    door.limit = 1e9
    assert until(lambda: player.status()['ended'])
    assert round(door.written) == 8                  # the first song (2 s, heard before), then all three in their new order


def test_the_same_song_twice_in_the_queue_is_two_places(player, lib, speakers):
    one = songs(lib, '1977')[0]
    player.play([one, one], on='kitchen')
    door = speakers['kitchen']
    door.limit = 2.5
    assert until(lambda: door.written >= 2.5)
    door.heard = 2.5
    assert player.status()['index'] == 1


def test_a_playlist_loaded_while_nothing_plays_waits_for_play(player, lib, speakers):
    player.load(songs(lib, 'the album 40oz to freedom'), 'Forty')
    s = player.status()
    assert s['name'] == 'Forty' and s['paused'] and len(s['queue']) == 3 and s['on'] is None
    player.play(on='kitchen')
    assert until(lambda: player.status()['ended'])
    assert player.status()['name'] == 'Forty'


def test_a_playlist_loaded_while_music_plays_plays(player, lib, speakers):
    door = holding(player, lib, speakers)
    player.load(songs(lib, '1977')[:1], 'One')
    assert until(lambda: player.marks and not player.status()['paused'])
    assert titles(player) == ['1977'] and player.status()['name'] == 'One'


def test_a_song_picked_while_a_queue_plays_goes_in_after_the_one_playing(player, lib, speakers):
    door = holding(player, lib, speakers)
    player.name = 'Forty'
    player.play_now(songs(lib, '1977')[0], on='kitchen')
    assert titles(player) == ['Waiting for My Ruca', '1977', '40oz to Freedom', 'Smoke Two Joints']
    s = player.status()
    assert s['index'] == 1 and not s['paused'] and s['name'] == 'Forty'


def test_songs_added_to_a_queue_that_ended_are_next(player, lib, speakers):
    player.play(songs(lib, '1977')[:1], on='kitchen')
    assert until(lambda: player.status()['ended'])
    player.add(songs(lib, 'ruca'))
    s = player.status()
    assert not s['ended'] and s['index'] == 1 and s['track']['title'] == 'Waiting for My Ruca'


def test_the_queue_comes_back_paused_after_a_restart(player, lib, speakers):
    door = holding(player, lib, speakers, at=2.5)
    player.name = 'Forty'
    kept = player.kept()
    assert kept['index'] == 1 and abs(kept['t'] - 0.5) < 0.1 and kept['on'] == 'kitchen' and len(kept['ids']) == 3
    player.stop()
    assert player.restore(kept, lib.songs()) is True
    s = player.status()
    assert s['paused'] and s['index'] == 1 and abs(s['t'] - 0.5) < 0.1 and s['name'] == 'Forty' and s['on'] is None
    assert player.restore(kept, lib.songs()) is False            # never over a queue that is there
    player.stop()
    gone = dict(kept, ids=kept['ids'][1:] + ['no-such-song'])
    assert player.restore(gone, lib.songs()) and player.status()['index'] == 0 and player.status()['t'] == 0


# ── what the scouts found (2026-12-30) ──

def test_a_shuffle_does_not_bring_back_the_songs_already_heard(player, lib, speakers):
    door = holding(player, lib, speakers, at=4.5)    # the third song plays: two were heard in this stretch
    player.shuffle()
    assert titles(player)[0] == 'Smoke Two Joints' and player.status()['index'] == 0
    door.limit = 1e9
    assert until(lambda: player.status()['ended'])
    assert round(door.written) == 10                 # the 4.5 s heard, the rest of that song, then the other two once each


def test_taking_out_a_song_already_heard_does_not_interrupt_the_one_playing(player, lib, speakers):
    door = holding(player, lib, speakers, at=4.5)
    clears = door.log.count(('clear',))
    player.remove(0)
    s = player.status()
    assert door.log.count(('clear',)) == clears and s['track']['title'] == 'Smoke Two Joints' and not s['paused']


def test_a_song_added_while_the_last_seconds_play_out_is_played(player, lib, speakers):
    import threading
    player.play(songs(lib, '1977')[:1], on='kitchen')
    door = speakers['kitchen']
    held = threading.Event()
    real = door.drain

    def drain():
        held.wait(2)                                 # the last seconds play out
        return real()
    door.drain = drain
    assert until(lambda: round(door.written) == 2)
    player.add(songs(lib, 'ruca'))
    held.set()
    assert until(lambda: player.status()['ended'])
    assert round(door.written) == 2 and ('clear',) in door.log       # the stream began again, with the added song
    assert player.status()['track']['title'] == 'Waiting for My Ruca'


def test_a_place_said_from_before_a_jump_is_not_taken(player, lib):
    player.play(songs(lib, 'the album 40oz to freedom'), on=music_player.BROWSER)
    first = player.status()['track']['id']
    was = player.status()['moved']
    player.beat('tab-a', first, 1.5, moved=was)
    player.seek('0.2')
    assert abs(player.beat('tab-a', first, 1.6, moved=was)['t'] - 0.2) < 0.2     # the page has not followed the seek yet
    assert abs(player.beat('tab-a', first, 0.4, moved=player.status()['moved'])['t'] - 0.4) < 0.2


def test_a_page_that_leaves_hands_the_music_on_and_one_that_cannot_play_skips(player, lib):
    player.play(songs(lib, 'the album 40oz to freedom'), on=music_player.BROWSER)
    first = player.status()['track']['id']
    player.beat('tab-a', first, 0.5)
    assert player.beat('tab-b', first, 0.0)['tab'] == 'tab-a'
    assert player.beat('tab-a', '', leave=True)['tab'] == ''
    assert player.beat('tab-b', '', playing=False)['tab'] == 'tab-b'
    s = player.beat('tab-b', first, 0.0, failed=True)
    assert s['index'] == 1 and 'cannot play' in s['error']


def test_the_page_a_person_pressed_play_on_has_the_music(player, lib):
    player.play(songs(lib, '1977'), on=music_player.BROWSER)
    player.beat('tab-a', '', playing=False)          # a background page answered first
    player.claim('tab-b')
    assert player.status()['tab'] == 'tab-b'


def test_a_speaker_that_is_not_there_leaves_what_plays_alone(player, lib, speakers, monkeypatch):
    from core.devices import sound
    door = holding(player, lib, speakers)
    real = sound.door

    def find(device):
        if device == 'attic':
            raise RuntimeError("There is no device named 'attic'.")
        return real(device)
    monkeypatch.setattr(sound, 'door', find)
    import pytest
    with pytest.raises(RuntimeError):
        player.play(songs(lib, '1977'), on='attic')
    s = player.status()
    assert s['on'] == 'kitchen' and not s['paused'] and s['track']['title'] == 'Waiting for My Ruca' and len(s['queue']) == 3


def test_play_while_it_already_plays_there_begins_nothing_again(player, lib, speakers):
    door = holding(player, lib, speakers)
    clears = door.log.count(('clear',))
    player.play()
    player.play(on='kitchen')
    assert door.log.count(('clear',)) == clears and not player.status()['paused']


def test_a_speaker_that_fails_is_let_go_and_the_next_play_opens_it_anew(player, lib, speakers):
    door = holding(player, lib, speakers)

    def broken(pcm):
        raise OSError('the sound device went away')
    door.write = broken
    door.limit = 1e9
    assert until(lambda: 'went away' in player.status()['error'])
    assert until(lambda: door.log[-1] == ('close',))
    assert player.status()['paused'] and player.status()['on'] is None
    player.play()
    assert until(lambda: speakers['kitchen'] is not door and player.status()['ended'])


def test_a_song_that_cannot_be_read_is_skipped(player, lib, speakers, tmp_path):
    album = [dict(t) for t in songs(lib, 'the album 40oz to freedom')]
    album[1]['src'] = str(tmp_path / 'gone.wav')
    player.play(album, on='kitchen')
    assert until(lambda: player.status()['ended'])
    assert round(speakers['kitchen'].written) == 4 and 'could not be read' in player.status()['error']


def test_a_play_that_lands_as_the_speaker_is_given_back_takes_it_anew(player, lib, speakers, monkeypatch):
    monkeypatch.setattr(music_player, 'END_HOLD_S', 0.05)
    monkeypatch.setattr(music_player, 'REST_S', 0.05)
    player.play(songs(lib, '1977')[:1], on='kitchen')
    first = speakers['kitchen']
    assert until(lambda: first.log[-1] == ('close',))            # the queue ended, the speaker was given back
    assert player.status()['on'] is None
    player.play()
    assert until(lambda: speakers['kitchen'] is not first and speakers['kitchen'].written > 0)
