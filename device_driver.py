# device_driver.py - the music player as a device: a HUB. One thing is the player (the queue, what
# plays); the others are the speakers it can play on, every device that takes a stream of sound
# (core/devices/sound.py). She names a speaker in `part`:
#
#   device_action(device="music", action="find", value="ana tijoux")
#   device_action(device="music", action="play", value="1977", part="bedroom")
#   device_action(device="music", action="pause")
#
# A speaker's own volume and its stop stay that device's; `volume` here is the same knob, for a call
# that is already about the music.
import sys
import time
from pathlib import Path

_PLUGIN_ROOT = str(Path(__file__).absolute().parent)          # .absolute(), never .resolve()
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

import music_library as library  # noqa: E402
import music_player  # noqa: E402

LISTED = 20                 # songs a find shows
START_WAIT_S = 4.0          # a play is answered once the speaker took it, or said why not
PLAYER, PAGE = '@player', '@browser'    # the hub's own two things: no device can be named so (a device id has no @)
OLD_CORE = 'Playing on a speaker needs Sapphire 2.18.4 or newer.'

KINDS = {
    'music': {'label': 'Player', 'help': 'the queue and what plays', 'actions': {
        'find': {'help': 'look through the songs by title, artist, album or genre', 'example': 'intro', 'values': '<words>'},
        'now': {'help': 'what plays, where, and what comes next', 'example': ''},
        'pause': {'help': 'pause the music', 'example': ''},
        'resume': {'help': 'go on where it paused', 'example': ''},
        'next': {'help': 'the next song', 'example': ''},
        'back': {'help': "the song's start, or the song before", 'example': ''},
        'stop': {'help': 'end the music and empty the queue', 'example': ''}}},
    'output': {'label': 'Speakers', 'help': 'where the music comes out', 'actions': {
        'play': {'help': 'play a song, an album, an artist or a playlist on this speaker; '
                         'with no value the music that plays moves here, queue and all', 'example': 'intro', 'values': '[<words>]'},
        'volume': {'help': "this speaker's volume", 'example': '40', 'values': '<0-100>|up|down'}}},
}


def clock(secs):
    secs = int(secs or 0)
    return f'{secs // 60}:{secs % 60:02d}'


def _song(t, long=False):
    if not t:
        return 'nothing'
    out = f'"{t.get("title")}"' + (f' by {t["artist"]}' if t.get('artist') else '')
    if long and t.get('album'):
        out += f' (album {t["album"]})'
    return out


def describe(device, config):
    return {k: {'label': v['label'], 'help': v['help'], 'actions': v['actions']} for k, v in KINDS.items()}


def _speakers():
    try:
        from core.devices import sound
    except ImportError:                     # a Sapphire before the sound door: the browser is the one output
        return []
    return sound.doors(online=False)


def _out(thing_id):
    """The player's name for one of the hub's speakers."""
    return music_player.BROWSER if thing_id == PAGE else thing_id


def status(device, config, secrets):
    things = [{'id': PLAYER, 'name': 'Player', 'kind': 'music', 'room': ''}]
    for d in _speakers():
        things.append({'id': d.id, 'name': d.label, 'kind': 'output', 'room': d.location})
    things.append({'id': PAGE, 'name': 'Browser', 'kind': 'output', 'room': ''})
    songs = library.count()
    return {'online': True, 'detail': f'{songs} songs, {len(things) - 1} speakers', 'has': list(KINDS), 'things': things,
            'readings': {'songs': str(songs), 'speakers': str(len(things) - 1)}}


def _now(p):
    s = p.status()
    t = s['track']
    if not t:
        return 'Nothing is queued.'
    rest = s['queue'][s['index'] + 1:]
    if s['ended']:
        head = f'The queue ended with {_song(t)}.'
    else:
        head = (f"{'Paused' if s['paused'] else 'Playing'} {_song(t, long=True)}, {clock(s['t'])} of {clock(t.get('dur'))}"
                + (f", on {s['on']}." if s['on'] else ', on no speaker now.'))
    if s['remote'] and not s['paused'] and not s['heard']:
        head += ' No Sapphire page is playing it right now: it is heard when one is open.'
    if rest:
        head += ' Next: ' + ', '.join(f'"{q["title"]}"' for q in rest[:3]) + (f' (+{len(rest) - 3} more)' if len(rest) > 3 else '') + '.'
    if s['error']:
        head += f" Last problem: {s['error']}"
    return head


def states(device, config, secrets):
    p = music_player.player()
    s = p.status()
    out = {PLAYER: _now(p)[:120]}
    try:
        from core.devices import engine
        seen = engine.statuses()
    except Exception:
        seen = {}
    for d in _speakers():
        view = seen.get(d.id) or {}
        if view.get('ts') and not view.get('online'):
            out[d.id] = 'unavailable'
        else:
            out[d.id] = ('paused here' if s['paused'] else 'playing') if s['on'] == d.id else 'free'
    out[PAGE] = ('paused here' if s['paused'] else 'playing' if s['heard'] else 'waiting for an open page') \
        if s['on'] == music_player.BROWSER else 'an open Sapphire page plays it'
    return out


def _found(words):
    hits = library.find(words)
    if not hits:
        return f"No song here fits '{words}'.", True      # a search that found nothing is an answer
    lines = [f'{i + 1}. "{t["title"]}" - {t["artist"] or "?"} - {t["album"] or "?"} ({clock(t["dur"])})'
             for i, t in enumerate(hits[:LISTED])]
    more = f'\n(+{len(hits) - LISTED} more: add a word)' if len(hits) > LISTED else ''
    return f"{len(hits)} song{'s' if len(hits) != 1 else ''} for '{words}':\n" + '\n'.join(lines) + more + \
           '\nplay takes the same words, or a title.', True


def _play(p, words, device_id):
    tracks = None
    if words:
        tracks = library.find(words)
        if not tracks:
            return f"Nothing was played: no song here fits '{words}'.", False
    elif not p.status()['queue']:
        return 'Nothing was played: nothing is queued. Say what to play.', False
    was = p.status()['on']
    try:
        p.play(tracks, on=device_id)
        if tracks is not None:
            p.name = ''                         # new songs: the queue is no longer the playlist it was loaded from
    except ImportError:
        return f'Nothing was played: {OLD_CORE}', False
    except Exception as e:
        return f'Nothing was played: {e}', False
    end = time.monotonic() + START_WAIT_S
    while time.monotonic() < end:
        s = p.status()
        if s['error']:
            return f"Nothing is playing: {s['error']}", False
        if s['on'] == device_id and p.started():
            break
        time.sleep(0.1)
    else:
        if device_id == music_player.BROWSER:
            p.pause()
            return ('Nothing is playing: no Sapphire page is playing it (none is open, or its browser wants one click '
                    'on the page first). It is queued and paused.'), False
        s = p.status()
        if s['error']:
            return f"Nothing is playing: {s['error']}", False
        if s['paused']:
            return 'Nothing is playing: it was paused again before it began.', False
        return (f"{_song(s['track'], long=True)} is queued on {device_id}, and the speaker has not begun it yet "
                f"(it may be busy). Ask now in a moment."), True
    s = p.status()
    rest = len(s['queue']) - s['index'] - 1
    moved = f' (moved from {was})' if was and was != device_id and not words else ''
    return (f"Playing {_song(s['track'], long=True)} on {device_id}{moved}" + (f', then {rest} more.' if rest > 0 else '.')), True


def run(device, capability, action, value, config, secrets, call_tool):
    p, value = music_player.player(), str(value or '').strip()
    things = device.get('things') or []
    if capability == 'output':
        if len(things) != 1:
            return 'Nothing was done: name one speaker in part.', False
        target = _out(things[0]['id'])
        if action == 'play':
            return _play(p, value, target)
        if action == 'volume':
            if target == music_player.BROWSER:
                return "The browser's volume is on its own page (the player's slider).", False
            try:
                from core.devices import sound
                return sound.door(target).volume(value)
            except ImportError:
                return OLD_CORE, False
            except Exception as e:
                return f'Its volume was not changed: {e}', False
    if capability == 'music':
        if action == 'find':
            return _found(value) if value else ('find takes words: a title, an artist, an album.', False)
        if action == 'now':
            return _now(p), True
        if not p.status()['queue']:
            return 'Nothing is queued.', False
        if action == 'pause':
            return ('Paused. ' if p.pause() else 'It was paused already. ') + _now(p), True
        if action == 'resume':
            if not p.out:
                return 'Nothing was done: no speaker had the music. Use play with a speaker in part.', False
            return _play(p, '', p.out)
        if action in ('next', 'back'):
            p.skip(1 if action == 'next' else -1)
            return _now(p), True
        if action == 'stop':
            p.stop()
            return 'The music is off and the queue is empty.', True
    return f"The music player has no {capability} / {action}.", False
