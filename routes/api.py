# routes/api.py - the player's doors for the page.
#
#   GET   state            what plays, where, and the queue
#   GET   outputs          where the music can come out
#   GET   find?q=          songs (no q: all of them)
#   POST  do               {action: play|pause|next|back|seek|stop|volume|jump|add|remove|shuffle|load, what?, id?, ids?,
#                           index?, playlist?, on?, to?, level?}. The queue IS the playlist: `load` makes a saved one
#                           the queue, and saving (POST playlists) keeps the queue under a name.
#   POST  beat             a page's word on the song it plays {tab, id, t, ended}
#   GET   file/{tid}       the song itself, with HTTP Range
#   GET   cover/{tid}      its cover
#   GET   library          the sources, how many songs each has, the playlists, the devices that have files
#   POST  sources          add a folder {path} or a device's folder {device, path}      (browser only)
#   DELETE sources/{sid}   take a source away                                           (browser only)
#   POST  rescan           read the sources again
#   POST  playlists        save {name, ids} (ids left out: the queue)
#   DELETE playlists/{name}
import re
import sys
from pathlib import Path

_PLUGIN_ROOT = str(Path(__file__).absolute().parent.parent)   # .absolute(), never .resolve()
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

import music_library as library  # noqa: E402
import music_player  # noqa: E402

SHOWN = ('id', 'title', 'artist', 'album', 'genre', 'track', 'dur')
LISTED = 2000               # songs one list shows (the page says when there are more)


def state(**_):
    return music_player.player().status()


def outputs(**_):
    """Where the music can come out: this browser, and every device that takes a stream of sound."""
    out = [{'id': music_player.BROWSER, 'label': 'This browser', 'room': ''}]
    try:
        from core.devices import sound
        out += [{'id': d.id, 'label': d.label, 'room': d.location} for d in sound.doors(online=False)]
    except Exception:
        pass
    return {'outputs': out}


def beat(body=None, **_):
    body = body or {}
    try:
        t = float(body.get('t') or 0)
    except (TypeError, ValueError):
        t = 0.0
    return music_player.player().beat(body.get('tab'), body.get('id'), t, bool(body.get('ended')), moved=body.get('moved'),
                                      playing=body.get('playing', True) is not False, failed=bool(body.get('failed')),
                                      leave=bool(body.get('leave')))


TYPES = {'.flac': 'audio/flac', '.mp3': 'audio/mpeg', '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.opus': 'audio/ogg',
         '.m4a': 'audio/mp4', '.aac': 'audio/aac', '.wav': 'audio/wav', '.aiff': 'audio/aiff', '.aif': 'audio/aiff',
         '.wma': 'audio/x-ms-wma', '.ape': 'audio/x-ape', '.wv': 'audio/x-wavpack'}
PICTURES = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}


def _span(header, size):
    """(first, last) byte a Range header asks for, None for the whole file, False for a range outside it."""
    m = re.fullmatch(r'\s*bytes=(\d*)-(\d*)\s*', str(header or ''))
    if not m or not (m.group(1) or m.group(2)):
        return None
    if not m.group(1):
        n = int(m.group(2))
        return (max(0, size - n), size - 1) if n else False
    first, last = int(m.group(1)), min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
    if m.group(2) and int(m.group(2)) < first:
        return None                             # a range that ends before it begins is no range: the whole file (RFC 9110)
    return (first, last) if first <= last else False


def _passed_on(request, door, rel, kind):
    """A song on a device, to the browser: the part the Range header asks for, read there as it is sent."""
    from fastapi.responses import Response, StreamingResponse
    try:
        size = int(door.stat(rel)['size'])
    except (OSError, ValueError) as e:
        return {'error': str(e) or 'The device did not answer.'}, 502
    span = _span(request.headers.get('range') if request else None, size)
    if span is False:
        return Response(status_code=416, headers={'Content-Range': f'bytes */{size}'})
    first, last = span or (0, size - 1)

    def body():
        f = door.open(rel)
        try:
            f.seek(first)
            left = last - first + 1
            while left > 0:
                piece = f.read(min(256 * 1024, left))
                if not piece:
                    break
                left -= len(piece)
                yield piece
        finally:
            f.close()
    head = {'Accept-Ranges': 'bytes', 'Content-Length': str(last - first + 1), 'Cache-Control': 'private, no-cache'}
    if span:
        head['Content-Range'] = f'bytes {first}-{last}/{size}'
    return StreamingResponse(body(), status_code=206 if span else 200, media_type=kind, headers=head)


def file(tid=None, request=None, **_):
    """The song itself, for a page's <audio>, with HTTP Range so seeking works."""
    from fastapi.responses import FileResponse
    t = library.by_id(str(tid or ''))
    if not t:
        return {'error': 'No such song.'}, 404
    kind = TYPES.get(Path(t['rel']).suffix.lower(), 'application/octet-stream')
    try:
        p = library.local_path(t)
        if p is None:
            door, rel = library.device_file(t)
            return _passed_on(request, door, rel, kind)
    except Exception as e:
        return {'error': str(e)}, 404
    return FileResponse(str(p), media_type=kind, headers={'Cache-Control': 'private, no-cache'})


def lib(**_):
    out = library.state()
    out['playlists'] = [{'name': n, 'songs': len(library.playlist(n))} for n in library.playlists()]
    try:
        from core.devices import files
        out['devices'] = [{'id': d.id, 'label': d.label} for d in files.doors(online=False)]
    except Exception:
        out['devices'] = []
    return out


def source_add(body=None, **_):
    body = body or {}
    try:
        library.add_source(body.get('path') or '', body.get('device') or '', str(body.get('label') or '')[:80])
    except Exception as e:
        return {'error': str(e)}, 400
    library.scan_soon()
    return lib()


def source_remove(sid=None, **_):
    if not library.remove_source(str(sid or '')):
        return {'error': 'No such source.'}, 404
    return lib()


def rescan(**_):
    library.scan_soon()
    return {'ok': True}


def playlist_save(body=None, **_):
    body = body or {}
    ids = body.get('ids')
    if not isinstance(ids, list):
        ids = [q['id'] for q in music_player.player().status()['queue']]
    try:
        music_player.player().name = library.save_playlist(body.get('name'), ids)
    except ValueError as e:
        return {'error': str(e)}, 400
    return lib()


def playlist_delete(name=None, **_):
    if not library.delete_playlist(str(name or '')):
        return {'error': 'There is no playlist of that name.'}, 404
    p = music_player.player()
    if p.name == str(name):
        p.name = ''
    return lib()


def cover(tid=None, **_):
    from fastapi.responses import FileResponse, Response
    t = library.by_id(str(tid or ''))
    art = library.cover(t) if t else None
    if not art:
        return {'error': 'No cover.'}, 404
    if isinstance(art, Path):
        return FileResponse(str(art), media_type=PICTURES.get(art.suffix.lower(), 'image/jpeg'),
                            headers={'Cache-Control': 'private, max-age=3600'})
    kind = 'image/png' if art[:4] == b'\x89PNG' else 'image/jpeg'
    return Response(content=art, media_type=kind, headers={'Cache-Control': 'private, max-age=3600'})


def find(query=None, **_):
    q = str((query or {}).get('q') or '')
    hits = library.find(q, limit=LISTED + 1) if q.strip() else library.everything()
    return {'songs': [{k: t.get(k) for k in SHOWN} for t in hits[:LISTED]], 'more': len(hits) > LISTED}


def do(body=None, **_):
    body = body or {}
    p, action = music_player.player(), str(body.get('action') or '')
    try:
        return _do(p, action, body)
    except ImportError:
        return {'error': 'Playing on a speaker needs Sapphire 2.18.4 or newer.'}, 400
    except Exception as e:
        return {'error': str(e)}, 400
    finally:
        if action in ('play', 'jump', 'load'):  # the page a person pressed play on is the one that plays it
            p.claim(body.get('tab'))


def _do(p, action, body):
    if action == 'play':
        tracks = None
        if body.get('id'):
            one = library.by_id(str(body['id']))
            tracks = [one] if one else []
        elif body.get('playlist'):
            tracks = library.playlist(str(body['playlist']))
        elif str(body.get('what') or '').strip():
            tracks = library.find(str(body['what']))
        if tracks is not None and not tracks:
            return {'error': 'No such song here.'}, 404
        index = 0
        if tracks and body.get('id') and body.get('album'):      # a song picked from the list
            if p.status()['queue']:
                return p.play_now(tracks[0], on=body.get('on'))  # a queue someone built is kept: the song goes in after the one playing
            album = library.album_of(tracks[0])                  # an empty queue: its album, from that song on
            if tracks[0] in album:
                index, tracks = album.index(tracks[0]), album
        out = p.play(tracks, index=index, on=body.get('on'))
        if tracks is not None:
            p.name = str(body.get('playlist') or '')
        return dict(out, name=p.name)
    if action == 'jump':
        return p.play(list(p.queue), index=int(body.get('index') or 0), on=body.get('on'))
    if action == 'add':
        ids = body.get('ids') if isinstance(body.get('ids'), list) else [body.get('id')]
        songs = [t for t in (library.by_id(str(i or '')) for i in ids[:5000]) if t]
        if not songs:
            return {'error': 'No such song here.'}, 404
        p.add(songs)
        return p.status()
    if action == 'load':
        songs = library.playlist(str(body.get('playlist') or ''))
        if not songs:
            return {'error': 'That playlist has no song that is still here.'}, 404
        p.load(songs, str(body['playlist']))
        return p.status()
    if action == 'remove':
        p.remove(int(body.get('index') if body.get('index') is not None else -1))
        return p.status()
    if action == 'shuffle':
        p.shuffle()
        return p.status()
    if action == 'pause':
        p.pause()
    elif action == 'next':
        p.skip(1)
    elif action == 'back':
        p.skip(-1)
    elif action == 'seek':
        p.seek(body.get('to') or 0)
    elif action in ('stop', 'clear'):
        p.stop()
    elif action == 'volume':
        device = str(body.get('on') or p.out or '')
        if not device or device == music_player.BROWSER:
            return {'error': "The browser's volume is its page's own."}, 400
        from core.devices import sound
        text, ok = sound.door(device).volume(str(body.get('level') or ''))
        return {'ok': ok, 'text': text, **p.status()}
    else:
        return {'error': 'no such action'}, 400
    return p.status()
