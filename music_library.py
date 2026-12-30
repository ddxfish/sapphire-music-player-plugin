# music_library.py - the songs: where they are read from, what each one is, a search over them,
# and the playlists.
#
# SOURCES are folders: on the Sapphire machine, or on a device that has files (a share on a NAS,
# core/devices/files.py). They are kept in the plugin's state. The person's own Music folder is
# there to begin with.
#
# The INDEX is one SQLite file, user/plugin_state/music_index.db: a row a song with what its tags
# say. A scan walks the sources and reads only the files that are new or changed (size and time),
# so a big library on a NAS is read once: every file opened there is a login of its own. The
# search runs over the rows held in memory.
#
# Nothing here writes to a source. The index holds titles and paths, never the sound.
import base64
import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path

logger = logging.getLogger('music')

AUDIO = {'.flac', '.mp3', '.ogg', '.oga', '.opus', '.m4a', '.aac', '.wav', '.aiff', '.aif', '.wma', '.ape', '.wv'}
IMAGES = ('.jpg', '.jpeg', '.png', '.webp')
COVER_NAMES = ('cover', 'folder', 'front', 'album')
SKIP = {'@eadir', '#recycle', '$recycle.bin', '.trash', 'lost+found', '#snapshot', '@recycle'}
MAX_DEPTH = 8
MAX_SONGS = 200000
NUMBERED = re.compile(r'^\s*(?:\d{1,3}\s*[-._ ]\s*){1,2}')      # "01 - 03 - 1977" -> "1977"
FIELDS = ('id', 'source', 'rel', 'size', 'mtime', 'title', 'artist', 'album', 'genre', 'track', 'dur')

_SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
    id TEXT PRIMARY KEY, source TEXT NOT NULL, rel TEXT NOT NULL, size INTEGER, mtime INTEGER,
    title TEXT, artist TEXT, album TEXT, genre TEXT, track INTEGER, dur REAL);
CREATE TABLE IF NOT EXISTS playlists (name TEXT PRIMARY KEY, made INTEGER);
CREATE TABLE IF NOT EXISTS playlist_songs (playlist TEXT NOT NULL, pos INTEGER NOT NULL, song TEXT NOT NULL,
    PRIMARY KEY (playlist, pos));
"""

MAX_SOURCES = 24
_lock = threading.RLock()           # the rows in memory, and the one connection
_scan = threading.Lock()            # one scan at a time
_again = threading.Event()          # a scan was asked for while one ran: it runs once more
_stop = threading.Event()           # the plugin is closing: a scan ends at its next file
_db = None
_songs = None                       # {id: song}, loaded from the index on first use
_state = {'scanning': False, 'read': 0, 'why': {}}     # why: {source id: what went wrong}


def db_path():
    from core.paths import PLUGIN_STATE_DIR
    return Path(PLUGIN_STATE_DIR) / 'music_index.db'


def _conn():
    global _db
    if _db is None:
        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _db = sqlite3.connect(str(path), check_same_thread=False)
        _db.executescript(_SCHEMA)
        if os.name != 'nt':
            try:
                os.chmod(path, 0o600)       # titles and paths: the person's own
            except OSError:
                pass
    return _db


def close():
    """The plugin is going: a scan that runs ends at its next file (it would open the index again after it
    was closed, and walk on in a module nobody holds any more), then the index is closed."""
    global _db, _songs
    _stop.set()
    if _scan.acquire(timeout=8):
        _scan.release()
    with _lock:
        if _db is not None:
            _db.close()
        _db = _songs = None


# ── sources ──
def _store():
    from core.plugin_loader import plugin_loader
    return plugin_loader.get_plugin_state('music')


def sources():
    """[{'id', 'kind': 'folder' | 'device', 'path', 'device', 'label'}]"""
    st = _store()
    got = st.get('sources')
    if got is None:                 # never set: the person's own Music folder to begin with
        home = Path.home() / 'Music'
        got = [{'id': 'home', 'kind': 'folder', 'path': str(home), 'device': '', 'label': 'Music'}] if home.is_dir() else []
        st.save('sources', got)
    return [dict(s) for s in got if isinstance(s, dict) and s.get('id')]


def _refused():
    """Why folders cannot be added on this install, or ''. A hosted Sapphire's disk is the hosting company's."""
    try:
        from core.devices import engine
        return engine.refusal() and 'Folders of the machine are not available on hosted Sapphire.'
    except Exception:
        return ''


def add_source(path='', device='', label=''):
    path, device = str(path or '').strip().strip('"').strip("'").strip(), str(device or '').strip().lower()
    why = _refused()
    if why:
        raise ValueError(why)
    if len(sources()) >= MAX_SOURCES:
        raise ValueError(f'{MAX_SOURCES} folders is the most. Take one away first.')
    if device:
        from core.devices import files
        door = files.door(device)                   # DeviceError in words
        path = files.clean(path)
        if path:
            door.stat(path)                         # OSError in words: no such folder there
        entry = {'kind': 'device', 'device': device, 'path': path, 'label': label or f'{door.label}: {path or "everything"}'}
    else:
        p = Path(path).expanduser()
        if not path or not p.is_absolute() or not p.is_dir():
            raise ValueError('That is not a folder on the Sapphire machine. Give its whole path.')
        if p.parent == p:
            raise ValueError('That is the whole machine. Pick the folder your music is in.')
        if not os.access(p, os.R_OK | os.X_OK):
            raise ValueError('Sapphire may not read that folder.')
        entry = {'kind': 'folder', 'device': '', 'path': str(p), 'label': label or p.name}
    have = sources()
    if any(s['kind'] == entry['kind'] and s['device'] == entry['device'] and
           (Path(s['path']) == Path(entry['path']) if entry['kind'] == 'folder' else s['path'] == entry['path']) for s in have):
        raise ValueError('That folder is already there.')
    entry['id'] = base64.urlsafe_b64encode(os.urandom(6)).decode().rstrip('=').replace('-', 'a').replace('_', 'b')
    _store().save('sources', have + [entry])
    return entry


def remove_source(sid):
    have = sources()
    left = [s for s in have if s['id'] != sid]
    if len(left) == len(have):
        return False
    _store().save('sources', left)
    with _lock:
        c = _conn()
        c.execute('DELETE FROM songs WHERE source = ?', (sid,))
        gone = [(i,) for (i,) in c.execute('SELECT DISTINCT song FROM playlist_songs') if _source_of(i) == sid]
        c.executemany('DELETE FROM playlist_songs WHERE song = ?', gone)     # its paths leave the playlists too
        c.commit()
        _load()
    return True


def _source_of(song_id):
    """The source id a song's id was made with."""
    try:
        return base64.urlsafe_b64decode(song_id + '=' * (-len(song_id) % 4)).decode('utf-8', 'replace').split('/', 1)[0]
    except Exception:
        return ''


def _named(rel):
    """A name the index can hold: a file name that is not text (an old rip's bytes, a share mounted with the
    wrong character set) is left out, never the end of the scan."""
    try:
        rel.encode('utf-8')
        return True
    except UnicodeEncodeError:
        return False


def _linked(path):
    """A folder that is a link to another place (a Windows junction: os.walk steps into those)."""
    if os.name != 'nt':
        return False
    try:
        return bool(os.lstat(path).st_file_attributes & 0x400)
    except (OSError, AttributeError):
        return False


def _door(device):
    from core.devices import files
    return files.door(device)


def _walk(src):
    """Every song file of one source: (rel, size, mtime). OSError when the source cannot be read."""
    if src['kind'] == 'device':
        door, top = _door(src['device']), src.get('path') or ''

        def go(path, depth):
            try:
                listed = door.list(path)
            except OSError:
                if not depth:
                    raise                   # the source itself did not answer: it keeps the songs it had
                return                      # one folder inside it could not be read: the rest still is
            for e in listed:
                name = e['name']
                if name.startswith('.') or name.lower() in SKIP:
                    continue
                rel = f'{path}/{name}' if path else name
                if e['dir']:
                    if depth < MAX_DEPTH:
                        yield from go(rel, depth + 1)
                elif Path(name).suffix.lower() in AUDIO and _named(rel):
                    yield (rel[len(top):].lstrip('/') if top else rel), int(e['size'] or 0), int(e['mtime'] or 0)
        yield from go(top, 0)
        return
    root = Path(src['path'])
    if not root.is_dir():
        raise FileNotFoundError(f"{root} is not there.")
    for folder, dirs, names in os.walk(root):
        depth = len(Path(folder).relative_to(root).parts)
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d.lower() not in SKIP
                         and not _linked(os.path.join(folder, d))) if depth < MAX_DEPTH else []
        for name in sorted(names):
            p = Path(folder) / name
            if name.startswith('.') or p.suffix.lower() not in AUDIO or not _named(name) or not _named(folder):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            yield p.relative_to(root).as_posix(), int(st.st_size), int(st.st_mtime)


def opener(song):
    """What the player opens: the file's path here, or (a song on a device) a call that gives a file to read."""
    src = next((s for s in sources() if s['id'] == song['source']), None)
    if not src:
        raise FileNotFoundError('The folder that song was in is no longer a source.')
    if src['kind'] == 'device':
        rel = f"{src['path']}/{song['rel']}" if src.get('path') else song['rel']
        return lambda: _door(src['device']).open(rel)
    root = Path(src['path']).resolve()
    p = (root / song['rel']).resolve()
    if root != p and root not in p.parents:
        raise FileNotFoundError('That song is not inside its folder.')    # a link that leads out of the source
    return str(p)


def local_path(song):
    """The song's path on this machine, or None for a song on a device."""
    src = opener(song)
    return None if callable(src) else Path(src)


def device_file(song):
    """(door, path there) for a song on a device."""
    src = next((s for s in sources() if s['id'] == song['source']), None)
    if not src or src['kind'] != 'device':
        raise FileNotFoundError('That song is not on a device.')
    return _door(src['device']), (f"{src['path']}/{song['rel']}" if src.get('path') else song['rel'])


# ── the index ──
def make_id(sid, rel):
    return base64.urlsafe_b64encode(f'{sid}/{rel}'.encode()).decode().rstrip('=')


def fold(text):
    """Words as a search reads them: no case, no accents, no punctuation, in any script. An apostrophe
    joins ("Don't" is found by "dont" and by "don't")."""
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c)).casefold()
    return re.sub(r'[\W_]+', ' ', re.sub(r"['\u2019\u02bc`]", '', text)).strip()


def _read(src):
    """What the file says it is: {'title', 'artist', 'album', 'genre', 'track', 'dur'}."""
    import av
    import music_player
    with music_player.opened(src) as c:
        tags = {str(k).lower(): str(v) for k, v in (c.metadata or {}).items()}
        au = next((s for s in c.streams if s.type == 'audio'), None)
        if au is not None:
            tags = {**{str(k).lower(): str(v) for k, v in (au.metadata or {}).items()}, **tags}
        out = {k: tags.get(k, '').strip()[:300] for k in ('title', 'artist', 'album', 'genre')}
        out['artist'] = out['artist'] or tags.get('album_artist', '').strip()[:300]
        m = re.match(r'\d+', tags.get('track', ''))
        out['track'] = int(m.group()) if m else 0
        out['dur'] = round(float(c.duration) / av.time_base, 1) if c.duration else 0.0
    return out


def _load():
    global _songs
    with _lock:
        rows = _conn().execute(f"SELECT {', '.join(FIELDS)} FROM songs").fetchall()
        songs = {}
        for r in rows:
            s = dict(zip(FIELDS, r))
            # what a search reads: the tags, and the song's path (an untagged library is named by its folders)
            s['words'] = fold(f"{s['title']} {s['artist']} {s['album']} {s['genre']} {s['rel'].rsplit('.', 1)[0]}")
            s['order'] = (fold(s['artist']).split(' feat')[0], fold(s['album']), s['track'] or 9999, s['rel'])
            s['name'] = fold(s['title'])
            songs[s['id']] = s
        _songs = songs
        return songs


def songs():
    with _lock:
        return _songs if _songs is not None else _load()


def scan():
    """Walk the sources and bring the index up to them. One at a time; a second call while one runs returns at once."""
    if not _scan.acquire(blocking=False):
        _again.set()                        # a folder added while one runs is read when it ends
        return False
    _stop.clear()
    _state.update(scanning=True, read=0, why={})
    try:
        _again.clear()
        have = dict(songs())
        for src in sources():
            seen, fresh = set(), []
            try:
                for rel, size, mtime in _walk(src):
                    if _stop.is_set():
                        return False
                    sid = make_id(src['id'], rel)
                    seen.add(sid)
                    old = have.get(sid)
                    if old and old['size'] == size and old['mtime'] == mtime:
                        continue
                    song = {'id': sid, 'source': src['id'], 'rel': rel, 'size': size, 'mtime': mtime,
                            'title': '', 'artist': '', 'album': '', 'genre': '', 'track': 0, 'dur': 0.0}
                    try:
                        song.update(_read(opener(song)))
                    except Exception as e:
                        logger.debug(f"[MUSIC] {rel}: its tags were not read ({e})")
                    p = Path(rel)
                    song['title'] = song['title'] or NUMBERED.sub('', p.stem).strip() or p.stem
                    song['album'] = song['album'] or (p.parent.name if p.parent.name else '')
                    fresh.append(song)
                    _state['read'] += 1
                    if len(fresh) >= 200:
                        _write(fresh)
                        fresh = []
                    if len(seen) >= MAX_SONGS:
                        break
            except Exception as e:
                _state['why'][src['id']] = str(e)[:200] or type(e).__name__
                logger.warning(f"[MUSIC] {src.get('label')}: not read: {e}")
                _write(fresh)
                continue                            # a source that did not answer keeps the songs it had
            _write(fresh)
            gone = [i for i, s in have.items() if s['source'] == src['id'] and i not in seen]
            if gone and not seen:
                # Every song gone at once is a folder that is not there right now (a drive not mounted is an
                # empty folder): its songs are kept. Forgetting them meant reading every tag again later.
                _state['why'][src['id']] = 'Nothing is in this folder right now. Its songs are kept: is the drive there?'
                continue
            if gone:
                with _lock:
                    _conn().executemany('DELETE FROM songs WHERE id = ?', [(i,) for i in gone])
                    _conn().commit()
        live = {s['id'] for s in sources()}
        with _lock:
            dead = [i for i, s in songs().items() if s['source'] not in live]
            if dead:
                _conn().executemany('DELETE FROM songs WHERE id = ?', [(i,) for i in dead])
                _conn().commit()
            _load()
        return True
    finally:
        _state.update(scanning=False)
        _scan.release()
        if _again.is_set() and not _stop.is_set():
            scan_soon()


def _write(rows):
    if not rows:
        return
    with _lock:
        _conn().executemany(f"INSERT OR REPLACE INTO songs ({', '.join(FIELDS)}) VALUES ({', '.join('?' * len(FIELDS))})",
                            [tuple(r[k] for k in FIELDS) for r in rows])
        _conn().commit()


def scan_soon():
    threading.Thread(target=scan, name='music-scan', daemon=True).start()


def state():
    count = {}
    for s in songs().values():
        count[s['source']] = count.get(s['source'], 0) + 1
    return {'scanning': _state['scanning'], 'read': _state['read'], 'songs': len(songs()),
            'sources': [dict(s, songs=count.get(s['id'], 0), why=_state['why'].get(s['id'], '')) for s in sources()]}


def count():
    return len(songs())


def _order(s):
    return s['order']


def everything():
    return sorted(songs().values(), key=_order)


FILLER = {'by', 'the', 'a', 'an', 'some', 'song', 'songs', 'album', 'track', 'music', 'from', 'of', 'playlist', 'play'}


def find(query, limit=500):
    """The songs every word of the query is in (title, artist, album, genre, its path), in album order. A
    playlist's name gives the playlist. A song whose title IS the query comes first, unless the
    query says "album". Words a person adds that no tag has ("1977 by Ana Tijoux", "some Sublime")
    are dropped when nothing fits with them."""
    q = fold(query)
    words = q.split()
    if not words:
        return []
    lean = [w for w in words if w not in FILLER]
    for name in playlists():
        if fold(name) and fold(name) in (q, ' '.join(w for w in words if w != 'playlist'), ' '.join(lean)):
            return playlist(name)
    have = list(songs().values())

    def fits(ws):
        return sorted((s for s in have if all(w in s['words'] for w in ws)), key=_order)
    hits = fits(words)
    if not hits and lean and lean != words:
        hits, q = fits(lean), ' '.join(lean)
    if 'album' in words and lean:           # "the album 40oz to Freedom": the album from its first song
        whole = [s for s in hits if [w for w in fold(s['album']).split() if w not in FILLER] == lean]
        if whole:
            return whole[:limit]
    exact = [s for s in hits if s['name'] == q]
    if not exact and 'by' in words[1:-1]:   # "1977 by Ana Tijoux": the song of that name by them
        cut = len(words) - 1 - words[::-1].index('by')
        title, who = ' '.join(words[:cut]), words[cut + 1:]
        exact = [s for s in hits if s['name'] == title and all(w in s['words'] for w in who)]
    if exact:
        hits = exact + [s for s in hits if s not in exact]
    return hits[:limit]


def by_id(tid):
    return songs().get(str(tid or ''))


def album_of(song):
    """The song's album, in order (the songs that share its album and its folder)."""
    folder = str(Path(song['rel']).parent)
    return sorted((s for s in songs().values() if s['source'] == song['source'] and s['album'] == song['album']
                   and str(Path(s['rel']).parent) == folder), key=_order)


# ── playlists ──
def playlists():
    with _lock:
        return [r[0] for r in _conn().execute('SELECT name FROM playlists ORDER BY name COLLATE NOCASE')]


def playlist(name):
    with _lock:
        ids = [r[0] for r in _conn().execute('SELECT song FROM playlist_songs WHERE playlist = ? ORDER BY pos', (name,))]
    have = songs()
    return [have[i] for i in ids if i in have]


def save_playlist(name, ids):
    name = re.sub(r'\s+', ' ', str(name or '')).strip()[:80]
    if not name:
        raise ValueError('A playlist needs a name.')
    if '/' in name or '\\' in name:
        raise ValueError('A playlist name cannot have a slash in it.')
    ids = [str(i) for i in ids if by_id(i)][:5000]
    if not ids:
        raise ValueError('There is no song to put in it.')
    with _lock:
        c = _conn()
        c.execute('INSERT OR REPLACE INTO playlists (name, made) VALUES (?, ?)', (name, int(time.time())))
        c.execute('DELETE FROM playlist_songs WHERE playlist = ?', (name,))
        c.executemany('INSERT INTO playlist_songs (playlist, pos, song) VALUES (?, ?, ?)', [(name, i, s) for i, s in enumerate(ids)])
        c.commit()
    return name


def delete_playlist(name):
    with _lock:
        c = _conn()
        n = c.execute('DELETE FROM playlists WHERE name = ?', (name,)).rowcount
        c.execute('DELETE FROM playlist_songs WHERE playlist = ?', (name,))
        c.commit()
    return bool(n)


# ── covers ──
def cover(song):
    """The song's cover: a Path (a picture in its folder), bytes (the picture inside the file), or None."""
    try:
        path = local_path(song)
    except OSError:
        return None
    if path is not None:
        src = next((s for s in sources() if s['id'] == song['source']), None)
        root = Path(src['path']).resolve() if src else None
        pics = []
        try:
            for p in sorted(path.parent.iterdir()):
                if p.suffix.lower() not in IMAGES or not p.is_file():
                    continue
                real = p.resolve()              # a picture that is a link out of the source is nobody's cover
                if root is None or (root != real and root not in real.parents):
                    continue
                pics.append((p, p.stat().st_size))
        except OSError:
            pics = []
        # a picture NAMED as the cover, the biggest of them (a ripper leaves a thumbnail beside the real one)
        named = [x for x in pics if any(n in x[0].stem.lower() for n in COVER_NAMES)]
        if named or pics:
            return max(named or pics, key=lambda x: x[1])[0]
    try:
        import music_player
        with music_player.opened(opener(song)) as c:
            for st in c.streams:
                if st.type == 'video':
                    for packet in c.demux(st):
                        got = bytes(packet) if packet.size else b''
                        if got[:3] == b'\xff\xd8\xff' or got[:8] == b'\x89PNG\r\n\x1a\n':
                            return got          # a picture, not a frame of a film that came with the song
                        break
    except Exception:
        pass
    return None
