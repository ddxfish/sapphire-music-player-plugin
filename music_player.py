# music_player.py - the player: one queue, one place, one speaker at a time.
#
# Here the SERVER is the player. It reads the file (PyAV), makes the sound the
# speaker takes, and writes it into that device's sound door
# (core/devices/sound.py): the door holds the writer to the device's own
# clock, mixes her voice in when she speaks there, and says when the sound
# was stopped from the device's side.
#
# The wake word is the stop. Said over the music (or a stop of her at that
# device), the music PAUSES and stays paused until someone asks for it again:
# her tool, the page, the Play place on a board's glass.
#
# Only the player's own thread writes to the door, clears it and closes it.
# Everything asked of the player (any thread) changes what it holds under the
# lock and wakes that thread.
import logging
import re
import threading
import time

logger = logging.getLogger('music')

WHO = 'music'               # the name a speaker is taken under
BROWSER = 'browser'         # the output that is a Sapphire page: the page plays the file itself and says where it is
TAB_S = 90                  # a page that has said nothing this long no longer has the music (a hidden tab's clock runs slow)
TAB_LIVE_S = 20             # ... and this long while it should be PLAYING: a page that plays says so every few seconds
REST_S = 5.0                # while paused: the door is told every this often (a board keeps its places up)
PAUSE_HOLD_S = 600          # paused this long: the speaker is given back (the queue and the place are kept)
END_HOLD_S = 8              # the queue ended: the speaker is given back after this
REFUSED_S = 45              # a device that takes no sound this long is not playing
BACK_S = 3.0                # Back within this of a song's start is the song before; later, the song's start
LISTEN_S = 8                # a board's mic listens up to this long after Talk
HEARD = re.compile(r'^Heard: "(.*)"$', re.S)
BAD_ROW = 3                 # this many songs in a row that cannot be read: the source is gone, the music pauses
# What a song file may BE. FFmpeg opens a file by what is in it, not by its name: a text file named
# .mp3 that is a playlist would have it read other files, or fetch from the net, as "the song".
FORMATS = 'flac,mp3,ogg,wav,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,aac,aiff,asf,ape,wv,tta,caf,mpc,mpc8'
SAFE = {'format_whitelist': FORMATS}
SAFE_FILE = {**SAFE, 'protocol_whitelist': 'file'}
READ_AHEAD = 256 * 1024

PLACES = {'top-left': 'Next', 'bottom-left': 'Back', 'top-right': 'Vol +', 'bottom-right': 'Vol -',
          'top': 'Stop', 'middle': 'Talk', 'bottom': 'Pause'}


def opened(src):
    """The song, open in PyAV. `src` is its path on this machine, or (a song on
    a device) a call that gives a file to read."""
    import av
    if callable(src):
        return av.open(src(), buffer_size=READ_AHEAD, options=dict(SAFE))
    return av.open(str(src), options=dict(SAFE_FILE))


def decoded(src, start, rate, mono=True):
    """The song from `start` seconds on as 16-bit PCM at `rate`, a piece at a time."""
    import av
    with opened(src) as c:
        au = next((s for s in c.streams if s.type == 'audio'), None)
        if au is None:
            raise RuntimeError('this file has no sound')
        if start > 0:
            try:
                c.seek(max(0, int((start - 0.2) * av.time_base)), backward=True, any_frame=False)
            except Exception:
                pass
        fit = av.AudioResampler(format='s16', layout='mono' if mono else 'stereo', rate=rate)
        width = 2 if mono else 4
        for frame in c.decode(au):
            if frame.pts is not None and start > 0:
                at = float(frame.pts * au.time_base)
                if at + frame.samples / float(frame.sample_rate or rate) <= start:
                    continue
            for piece in fit.resample(frame) or []:
                if piece is not None and piece.samples:
                    yield bytes(piece.planes[0])[:piece.samples * width]
        for piece in fit.resample(None) or []:
            if piece is not None and piece.samples:
                yield bytes(piece.planes[0])[:piece.samples * width]


class Player:
    def __init__(self):
        self.lock = threading.RLock()
        self.queue = []             # [{'id', 'title', 'artist', 'album', 'dur', 'src'}]
        self.index, self.place = 0, 0.0
        self.paused, self.ended = True, False
        self.out = None             # the device the sound goes to
        self.door = None
        self.thread = None
        self.marks = None           # the stretch playing: [(seconds written when it began, the song (None: past the last), its place)]
        self.name = ''              # the playlist the queue was loaded from or saved as
        self.dirty = False
        self.again = threading.Event()
        self.rest_at = time.monotonic()
        self.err = ''
        self.n = 0                  # every change has a number: a page asks only for what is newer
        self.moved = 0              # ... and so has every jump (a new song, a skip, a seek): a page playing it follows
        self.remote = False         # the output is a browser page: it plays, and says where it is (beat)
        self.beat_at = 0.0
        self.tab, self.tab_at = '', 0.0     # the page that has the music
        self.heard_at = 0.0                 # when a page last said it is PLAYING (not only there)

    # ── what is asked of it (any thread) ──
    def play(self, tracks=None, index=0, on=None, at=0.0):
        """Play these (or go on with what is held), on that device (or where it was)."""
        device = str(on or self.out or '').strip().lower()
        if not device:
            raise ValueError('No speaker is named.')
        if not (tracks if tracks is not None else self.queue):
            raise ValueError('Nothing is queued.')
        with self.lock:
            here = (device == self.out and self.remote) if device == BROWSER else \
                (device == self.out and self.door is not None and self.thread is not None and self.thread.is_alive())
        door = None
        if not here and device != BROWSER:      # the speaker is found BEFORE anything is changed: a device that is
            from core.devices import sound      # gone or takes no sound is said (DeviceError), and what plays plays on
            door = sound.door(device)
        with self.lock:
            if tracks is None and not self.paused and not self.ended:
                if here:
                    return self.status()        # it plays there already: nothing to begin again
                self.index, self.place = self.now()         # it plays: it goes on from here, on the other speaker
            if tracks is not None:          # (each place in the queue is a dict of its own: a song may be queued twice)
                self.queue = [dict(t) for t in tracks]
                self.index, self.place = min(max(0, int(index)), len(self.queue) - 1), max(0.0, float(at or 0))
            elif self.ended:
                self.index, self.place = 0, 0.0
            self.paused, self.ended, self.err = False, False, ''
            if tracks is not None:
                self.moved += 1
        if here:
            self._changed()
        elif device == BROWSER:
            self._take_browser()
        else:
            self._take(device, door)
        return self.status()

    def add(self, tracks):
        with self.lock:
            self.queue.extend(dict(t) for t in tracks)
            if self.ended and tracks:           # the queue had ended: it goes on with what was added
                self.index, self.place, self.ended = len(self.queue) - len(tracks), 0.0, False
        self._told()

    def _at(self, track):
        """Where that song is in the queue now, or None when it was taken out."""
        return next((k for k, q in enumerate(self.queue) if q is track), None)

    def _begun(self):
        """The songs the player has begun on AFTER the one heard now (the next one, in a song's last seconds).
        Never the ones already heard: the stretch playing holds every song since it began."""
        marks, door = self.marks, self.door
        if not marks or door is None or self.paused:
            return []
        p = door.played()
        return [t for s, t, _ in list(marks) if s > p and t is not None]

    def load(self, tracks, name=''):
        """The queue IS these songs from here (a playlist). What plays goes on playing, from the first of them."""
        if not self.paused and self.out:
            self.play(tracks, on=self.out)
        else:
            with self.lock:
                self.queue, self.index, self.place, self.ended = [dict(t) for t in tracks], 0, 0.0, False
                self.moved += 1
            self._changed()
        self.name = str(name or '')

    def play_now(self, track, on=None):
        """This song now, the queue kept: it goes in after the song that plays."""
        with self.lock:
            i, _ = self.now()
            queue = list(self.queue)
            queue.insert(min(len(queue), i + 1) if queue else 0, track)
            index, name = (min(len(queue) - 1, i + 1) if len(queue) > 1 else 0), self.name
        out = self.play(queue, index=index, on=on)
        self.name = name
        return out

    def remove(self, index):
        """One song out of the queue. The one that plays: the next one plays."""
        with self.lock:
            if not 0 <= index < len(self.queue):
                return False
            i, at = self.now()
            track = self.queue.pop(index)
            if not self.queue:
                empty = True
            else:
                empty = False
                ahead = any(t is track for t in self._begun())      # the player had begun on it (the song after this one, in its last seconds)
                if index == i:
                    self.index, self.place = i, 0.0
                    self.moved += 1
                    if i >= len(self.queue):
                        self.index, self.paused, self.ended, self.rest_at = len(self.queue) - 1, True, True, time.monotonic()
                    again = True
                else:
                    self.index, self.place, self.beat_at = (i - 1 if index < i else i), at, time.monotonic()
                    again = ahead and not self.paused
        if empty:
            self.stop()
        elif again:
            self._changed()
        else:
            self._told()
        return True

    def shuffle(self):
        """The queue in a new order. The song that plays stays where it is in time, and is the first."""
        import random
        with self.lock:
            if len(self.queue) < 2:
                return
            i, at = self.now()
            going = not self.paused or at > 0 or i > 0
            top = [self.queue[i]] if going and 0 <= i < len(self.queue) else []
            for t in self._begun():                     # ... and what the player has already begun on after it
                if top and all(t is not x for x in top) and self._at(t) is not None:
                    top.append(t)
            rest = [q for q in self.queue if all(q is not x for x in top)]
            random.shuffle(rest)
            self.queue = top + rest
            self.index, self.place, self.beat_at = 0, (at if top else 0.0), time.monotonic()
        self._told()

    def pause(self):
        with self.lock:
            if self.paused:
                return False
            self.index, self.place = self.now()
            self.paused, self.rest_at = True, time.monotonic()
        self._changed()
        return True

    def toggle(self):
        if self.paused:
            self.play()
        else:
            self.pause()

    def skip(self, by):
        """The next song (1) or the one before (-1). Back, later than a few seconds in, is this song's start."""
        with self.lock:
            i, at = self.now()
            if not (by < 0 and at > BACK_S):
                i += by
            if i >= len(self.queue):
                self.index, self.place, self.paused, self.ended = max(0, len(self.queue) - 1), 0.0, True, True
                self.rest_at = time.monotonic()
            else:
                self.index, self.place, self.ended = max(0, i), 0.0, False
            self.moved += 1
        self._changed()

    def seek(self, to):
        with self.lock:
            i, at = self.now()
            t = str(to).strip()
            secs = at + float(t) if t[:1] in '+-' else float(t)
            self.index, self.place, self.ended = i, max(0.0, secs), False
            self.moved += 1
        self._changed()

    def stop(self):
        """The music is over: the queue goes, the speaker is its device's own again."""
        with self.lock:
            thread, self.thread = self.thread, None
            door, self.door = self.door, None
            self.queue, self.index, self.place, self.paused, self.ended, self.marks = [], 0, 0.0, True, False, None
            self.remote, self.tab, self.name = False, '', ''
        self.again.set()
        if door:
            door.cut()
        if thread and thread is not threading.current_thread() and thread.is_alive():
            thread.join(6)
        self._told()

    def kept(self):
        """The queue as it is kept over a restart: {'ids', 'index', 't', 'name', 'on'}."""
        with self.lock:
            i, at = self.now()
            return {'ids': [q['id'] for q in self.queue], 'index': i, 't': round(at, 1), 'name': self.name, 'on': self.out or ''}

    def restore(self, kept, songs):
        """The queue a restart ended, back as it was and paused: `songs` is {id: song}."""
        tracks = [dict(songs[i]) for i in (kept or {}).get('ids') or [] if i in songs]
        with self.lock:
            if self.queue or not tracks:
                return False
            same = len(tracks) == len(kept['ids'])          # a song that is gone: from the top, not from a place that is another song's now
            self.queue = tracks
            self.index = min(len(tracks) - 1, max(0, int(kept.get('index') or 0))) if same else 0
            self.place = max(0.0, float(kept.get('t') or 0)) if same else 0.0
            self.paused, self.ended, self.name = True, False, str(kept.get('name') or '')
            self.out = str(kept.get('on') or '') or None
        return True

    def volume(self, value):
        door = self.door
        if not door:
            return 'Nothing is playing on a speaker.', False
        return door.volume(value)

    def now(self):
        """(queue index, seconds into that song) as it is HEARD now."""
        marks, door = self.marks, self.door
        if self.remote and not self.paused:
            t = self.queue[self.index] if 0 <= self.index < len(self.queue) else {}
            return self.index, min(self.place + time.monotonic() - self.beat_at, float(t.get('dur') or 0) or 1e9)
        if self.paused or not marks or door is None:
            return self.index, self.place
        p = door.played()
        track, off, at = marks[0][1], marks[0][2], 0.0
        for s, t, o in list(marks):
            if s <= p:
                track, off, at = t, o, s
        if track is None:                           # past the last song: its end plays out
            return max(0, len(self.queue) - 1), 0.0
        i = self._at(track)
        if i is None:                               # taken out of the queue while it played
            return min(self.index, max(0, len(self.queue) - 1)), 0.0
        return i, off + p - at

    def started(self):
        """The speaker has taken the stretch that plays now."""
        door = self.door
        if self.remote:
            return bool(self.tab) and time.monotonic() - self.heard_at < 10      # a page says it PLAYS it (a page that may not is only there)
        return bool(self.marks and door and door.played() > 0)

    def heard(self):
        """Someone can hear it: a speaker has it, or (in a browser) a page said lately that it plays."""
        if self.remote:
            return bool(self.tab) and time.monotonic() - self.heard_at < TAB_LIVE_S
        return self.door is not None

    def claim(self, tab):
        """The page a person just pressed play on has the music, whichever page answered first."""
        tab = str(tab or '')[:40]
        with self.lock:
            if self.remote and tab:
                self.tab, self.tab_at = tab, time.monotonic()

    def beat(self, tab, tid, t=0.0, ended=False, moved=None, playing=True, failed=False, leave=False):
        """A page's word on the song it plays: where it is, that it ended, that it cannot play it, or that
        the page is going away. The first page to say so has the music. `moved`: the jump the page has
        followed; a place said from before a newer jump is not taken (a seek was undone by the page's own
        next word, scouts 2026-12-30)."""
        tab, go = str(tab or '')[:40], False
        with self.lock:
            now = time.monotonic()
            if not self.remote or not tab:
                return self.status()
            if leave:
                gone = self.tab == tab
                if gone:
                    self.tab = ''               # the next page to say so has it
        if leave:
            if gone:
                self._told()                    # ... and the open ones hear it at once
            return self.status()
        with self.lock:
            now = time.monotonic()
            if not self.remote:
                return self.status()
            if self.tab and self.tab != tab and now - self.tab_at < (TAB_S if self.paused else TAB_LIVE_S):
                return self.status()            # another page has it
            self.tab, self.tab_at = tab, now
            cur = self.queue[self.index] if 0 <= self.index < len(self.queue) else None
            if cur and cur['id'] == str(tid or '') and not self.paused:
                if playing:
                    self.heard_at = now
                if ended or failed:
                    go = True
                    if failed:
                        self.err = f'This browser cannot play "{cur.get("title")}": it was skipped.'
                elif moved is None or str(moved) == str(self.moved):
                    self.place, self.beat_at = max(0.0, float(t or 0)), now
        if go:
            self.skip(1)
        return self.status()

    def status(self):
        with self.lock:
            i, at = self.now()
            t = self.queue[i] if 0 <= i < len(self.queue) else None
            return {'n': self.n, 'on': self.out if (self.door or self.remote) else None, 'paused': self.paused, 'ended': self.ended,
                    'index': i, 't': round(at, 1), 'error': self.err, 'moved': self.moved, 'remote': self.remote, 'tab': self.tab,
                    'name': self.name, 'heard': self.heard(),
                    'track': {k: t.get(k) for k in ('id', 'title', 'artist', 'album', 'dur')} if t else None,
                    'queue': [{k: q.get(k) for k in ('id', 'title', 'artist', 'album', 'dur')} for q in self.queue]}

    # ── inside ──
    def _told(self):
        self.n += 1
        try:                                    # every open page hears it: the player's page, and the one that plays
            from core import acting
            from core.event_bus import publish
            publish('music_changed', {'n': self.n}, owner=acting.person() or acting.EVERYONE)
        except Exception:
            pass

    def _changed(self):
        with self.lock:
            self.marks = None
            self.dirty = True
            self.beat_at = time.monotonic()
            door = self.door
        self.again.set()
        if door:
            door.cut()
        self._told()

    def _let_go(self):
        """The speaker that had the music is its device's own again."""
        with self.lock:
            old, was = self.thread, self.door
            self.thread = self.door = None
        self.again.set()
        if was:
            was.cut()
        if old and old is not threading.current_thread() and old.is_alive():
            old.join(6)

    def _take_browser(self):
        """The sound comes out of a Sapphire page from here: the page plays the file and says where it is."""
        self._let_go()
        with self.lock:
            self.out, self.remote, self.marks, self.dirty = BROWSER, True, None, False
            self.tab, self.beat_at, self.heard_at = '', time.monotonic(), 0.0
        self._told()

    def _take(self, device, door):
        """The sound goes to that device from here: the old speaker is let go, the new one is opened."""
        self._let_go()
        with self.lock:
            self.out, self.door, self.marks, self.dirty, self.remote = device, door, None, False, False
            try:
                from core import acting
                self.thread = acting.spawn(self._run, args=(door,), name=f'music-{device}')
            except Exception:
                self.thread = threading.Thread(target=self._run, args=(door,), name=f'music-{device}', daemon=True)
            self.thread.start()
        self._told()

    def _places(self):
        return dict(PLACES, bottom='Play' if self.paused else 'Pause')

    def _run(self, door):
        try:
            door.open(WHO, on_stop=self._stopped, on_press=self._press, places=self._places())
        except Exception as e:
            with self.lock:
                if self.door is door:           # (a newer speaker has the music: this one's failure is not its)
                    self.err, self.paused = str(e)[:200], True
                    self.door = self.thread = None
            logger.warning(f"[MUSIC] {door.id}: its speaker was not taken: {e}")
            self._told()
            return
        logger.info(f"[MUSIC] playing on {door.id} at {door.rate} Hz")
        door.show(self._card)                   # a speaker with a glass shows what plays
        refused = None
        try:
            while self.door is door:
                self.again.clear()
                if self.dirty:
                    self.dirty = False
                    door.clear()
                if self.door is not door:
                    break
                door.name(self._places())
                door.show(self._card)           # what changed is on the glass with the next packet
                if self.paused:
                    with self.lock:             # given back: decided and said under the lock, so a play that lands now takes the speaker anew
                        leave = self.paused and self.door is door and \
                            time.monotonic() - self.rest_at > (END_HOLD_S if self.ended else PAUSE_HOLD_S)
                        if leave:
                            self.door = None    # the speaker is its device's own again; the queue and the place stay
                    if leave:
                        break
                    door.rest()
                    self.again.wait(REST_S)
                    continue
                try:
                    self._stream(door)
                    refused = None
                except Exception as e:
                    from core.devices import sound
                    now = time.monotonic()
                    if isinstance(e, sound.Refused) and now - (refused or now) < REFUSED_S:
                        refused = refused or now
                        self.dirty = True       # the same stretch again in a moment: nothing of the song is skipped
                        self.again.wait(0.5)
                        continue
                    logger.warning(f"[MUSIC] {door.id}: the music stopped: {type(e).__name__}: {e}")
                    with self.lock:
                        if self.door is door:   # (a newer speaker has the music: this one's failure is not its)
                            self.err = f'{type(e).__name__}: {e}'[:200]
                            self.index, self.place = self.now()
                            self.paused, self.rest_at, self.marks = True, time.monotonic(), None
                            self.door = None
                    break                       # the speaker is let go: the next play opens it anew (a sound device that went away is not written into again)
        finally:
            door.close()
            with self.lock:
                if self.thread is threading.current_thread():
                    self.thread = None
                if self.door is door:
                    self.door = None
                    self.paused = True
            logger.info(f"[MUSIC] {door.id}: its speaker is its own again")
            self._told()

    def _stream(self, door):
        """Play from (index, place) until the queue ends or something is asked."""
        with self.lock:
            i, start = self.index, self.place
            track = self.queue[i] if 0 <= i < len(self.queue) else None
            marks = [(0.0, track, start)]
            if self.dirty or self.paused:
                return
            self.marks = marks
        rate, wrote, width, last, bad = door.rate, 0.0, 2 * door.channels, None, 0
        import music_library
        while track is not None:
            logger.info(f"[MUSIC] {door.id}: a song from {start:.0f} s")
            logger.debug(f"[MUSIC] {door.id}: {track.get('title')}")
            last = track
            try:
                pieces = decoded(track.get('src') or music_library.opener(track), start, rate, mono=door.channels == 1)
            except Exception as e:
                pieces, self.err = iter(()), f'"{track.get("title")}" could not be read: it was skipped ({e})'[:200]
            while True:
                try:
                    pcm = next(pieces)
                except StopIteration:
                    break
                except Exception as e:          # a file that cannot be read is skipped: the queue plays on
                    self.err = f'"{track.get("title")}" could not be read: it was skipped ({e})'[:200]
                    logger.info(f"[MUSIC] {door.id}: a song could not be read: {e}")
                    bad += 1
                    if bad >= BAD_ROW:
                        raise RuntimeError(f'{bad} songs in a row could not be read. Is their folder still there?')
                    break
                if self.again.is_set() or not door.write(pcm):
                    return
                wrote, bad = wrote + len(pcm) / width / rate, 0
            with self.lock:                     # the song after it, in the queue as it is NOW (it may have been shuffled, or this one taken out)
                at = self._at(track)
                i = at + 1 if at is not None else i
                track = self.queue[i] if i < len(self.queue) else None
            start = 0.0
            marks.append((wrote, track, 0.0))
            door.show(self._card)
            self._told()
        if door.drain() and not self.again.is_set():
            with self.lock:
                at = self._at(last) if last is not None else None
                if at is not None and at + 1 < len(self.queue):
                    # a song was added while the last seconds played out: the queue goes on with it
                    self.index, self.place, self.marks, self.dirty = at + 1, 0.0, None, True
                else:
                    self.index, self.place = (at if at is not None else max(0, len(self.queue) - 1)), 0.0
                    self.paused, self.ended, self.marks, self.rest_at = True, True, None, time.monotonic()
            self._told()

    def _card(self, w, h):
        """What plays, as a picture for a speaker's glass."""
        import music_card
        with self.lock:
            i, at = self.now()
            t = self.queue[i] if 0 <= i < len(self.queue) else None
            then = self.queue[i + 1].get('title') if i + 1 < len(self.queue) else ''
            paused = self.paused
        return music_card.card(w, h, t, at, paused, then)

    def _stopped(self):
        """The door's word: the sound was stopped from the device's side (its wake word, a stop of her there)."""
        was = self.pause()
        if was:
            logger.info(f"[MUSIC] {self.out}: stopped from the device's side: paused")
        return was

    def _press(self, place, how='short'):
        """A tap on one of a board's places: the person's own hand on the player."""
        logger.info(f"[MUSIC] {self.out}: {place} tapped")
        if place == 'bottom':
            self.toggle()
        elif place == 'top-left':
            self.skip(1)
        elif place == 'bottom-left':
            self.skip(-1)
        elif place in ('top-right', 'bottom-right'):
            self.volume('up' if place == 'top-right' else 'down')
        elif place == 'top':
            self.stop()
        elif place == 'middle':
            self.pause()
            threading.Thread(target=self._hear, args=(self.out,), name='music-listen', daemon=True).start()

    def _hear(self, device):
        """Talk: the music is paused and the board's mic listens now. What was said is her turn there."""
        time.sleep(0.6)                         # the board drops the sound first: the mic hears the room
        try:
            from core.devices import engine, voice
            said, ok = engine.run(device, 'mic', 'listen', str(LISTEN_S), owner=True)
            heard = HEARD.match(str(said or '').strip()) if ok else None
            if heard and heard.group(1).strip():
                voice.spoken(device, heard.group(1).strip())
        except Exception as e:
            logger.info(f"[MUSIC] {device}: the board could not listen ({e})")


_player = Player()


def heard_here():
    """The wake word was heard on the Sapphire machine (core's sound.listen): music coming out of a browser pauses."""
    return _player.remote and _player.pause()


def player():
    return _player
