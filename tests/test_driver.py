"""The music hub as she uses it: what each call answers."""
import pytest

import music_player
from conftest import load, until

DEVICE = {'id': 'music', 'label': 'Music', 'location': ''}


@pytest.fixture
def hub(lib, speakers, monkeypatch):
    driver = load('device_driver')
    speakers['class'].limit0, speakers['class'].heard0 = 0.5, 1e9      # a speaker that holds the song, and hears what it took
    p = music_player.player()
    monkeypatch.setattr(p, '_told', lambda: None)
    yield driver
    p.stop()


def run(driver, kind, action, value='', thing=None):
    device = dict(DEVICE, things=[{'id': thing, 'kind': kind}] if thing else [{'id': 'player', 'kind': 'music'}])
    return driver.run(device, kind, action, value, {}, {}, None)


def test_every_example_in_her_help_runs_as_it_is_written(hub, speakers):
    said = hub.describe(DEVICE, {})
    assert set(said) == {'music', 'output'}
    for kind in said.values():
        assert len(kind['help']) < 120 and all('help' in a for a in kind['actions'].values())
    # play first, so the actions that need a queue have one; then every action with its own example
    assert run(hub, 'output', 'play', said['output']['actions']['play']['example'], thing='kitchen')[1] is True
    for name, kind in said.items():
        for action, a in kind['actions'].items():
            if action != 'stop':
                text, ok = run(hub, name, action, a['example'], thing='kitchen' if name == 'output' else None)
                assert ok, (action, text)
    assert run(hub, 'music', 'stop')[1] is True


def test_the_hubs_own_things_cannot_be_mistaken_for_a_device(hub, monkeypatch):
    class Door:
        def __init__(self, i):
            self.id, self.label, self.location = i, i, ''
    monkeypatch.setattr(hub, '_speakers', lambda: [Door('player'), Door('browser')])     # two devices with unlucky names
    ids = [t['id'] for t in hub.status(DEVICE, {}, {})['things']]
    assert ids == ['@player', 'player', 'browser', '@browser'] and len(set(ids)) == 4


def test_a_play_the_speaker_has_not_begun_is_not_called_playing(hub, speakers, monkeypatch):
    monkeypatch.setattr(hub, 'START_WAIT_S', 0.3)
    speakers['class'].heard0 = 0.0                   # a speaker that took nothing yet (it is busy)
    text, ok = run(hub, 'output', 'play', 'intro', thing='kitchen')
    assert ok and 'has not begun it yet' in text and not text.startswith('Playing')


def test_find_lists_songs_and_says_when_there_are_none(hub):
    text, ok = run(hub, 'music', 'find', 'sublime 40oz')
    assert ok and '3 songs' in text and '"Smoke Two Joints"' in text
    assert run(hub, 'music', 'find', 'zzz') == ("No song here fits 'zzz'.", True)     # nothing found is an answer, not a failure


def test_play_names_the_song_the_speaker_and_what_follows(hub, speakers):
    text, ok = run(hub, 'output', 'play', '1977 by ana tijoux', thing='kitchen')
    assert ok and text.startswith('Playing "1977"')
    text, ok = run(hub, 'output', 'play', 'the album 40oz to freedom', thing='kitchen')
    assert ok and text.startswith('Playing "Waiting for My Ruca"') and 'on kitchen' in text and 'then 2 more' in text


def test_play_for_words_nothing_fits_does_nothing(hub):
    text, ok = run(hub, 'output', 'play', 'zzz', thing='kitchen')
    assert not ok and text.startswith('Nothing was played')
    assert run(hub, 'output', 'play', '', thing='kitchen')[1] is False       # and nothing is queued to move


def test_the_transport_answers_with_what_plays_now(hub, speakers):
    run(hub, 'output', 'play', 'the album 40oz to freedom', thing='kitchen')
    text, ok = run(hub, 'music', 'pause')
    assert ok and text.startswith('Paused.')
    assert run(hub, 'music', 'pause')[0].startswith('It was paused already')
    assert run(hub, 'music', 'next')[1] and music_player.player().status()['index'] == 1
    assert 'Paused "40oz to Freedom"' in run(hub, 'music', 'now')[0]
    assert run(hub, 'music', 'stop') == ('The music is off and the queue is empty.', True)
    assert run(hub, 'music', 'pause') == ('Nothing is queued.', False)


def test_a_move_says_where_the_music_came_from(hub, speakers):
    run(hub, 'output', 'play', 'the album 40oz to freedom', thing='kitchen')
    assert until(lambda: speakers['kitchen'].written >= 0.5)
    text, ok = run(hub, 'output', 'play', '', thing='bedroom')
    assert ok and '(moved from kitchen)' in text


def test_a_browser_with_no_page_open_is_said_and_nothing_plays(hub, monkeypatch):
    monkeypatch.setattr(hub, 'START_WAIT_S', 0.3)
    text, ok = run(hub, 'output', 'play', '1977', thing='@browser')
    assert not ok and 'no Sapphire page is playing it' in text and music_player.player().status()['paused']


def test_volume_is_the_speakers_own(hub, speakers):
    text, ok = run(hub, 'output', 'volume', '40', thing='kitchen')
    assert ok and ('volume', '40') in speakers['kitchen'].log
    assert run(hub, 'output', 'volume', '40', thing='@browser')[1] is False
