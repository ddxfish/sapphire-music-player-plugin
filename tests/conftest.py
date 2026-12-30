"""The music plugin's tests never touch the real install: the index is a file of the test's own,
the sources are a folder of the test's own, and no speaker is a real one."""
import importlib.util
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).absolute().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import music_library  # noqa: E402
import music_player  # noqa: E402


def tone(path, seconds=2.0, rate=16000):
    import numpy as np
    import soundfile as sf
    t = np.arange(int(seconds * rate)) / rate
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), (0.2 * np.sin(2 * np.pi * 440 * t)).astype('float32'), rate)
    return path


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """A library of five songs in two albums, indexed in a file of this test's own."""
    root = tmp_path / 'songs'
    for rel in ('Sublime/40oz to Freedom/01 - Waiting for My Ruca.wav', 'Sublime/40oz to Freedom/02 - 40oz to Freedom.wav',
                'Sublime/40oz to Freedom/03 - Smoke Two Joints.wav', 'Ana Tijoux/1977/01 - Intro.wav', 'Ana Tijoux/1977/03 - 1977.wav'):
        tone(root / rel)
    state = {'sources': [{'id': 'home', 'kind': 'folder', 'path': str(root), 'device': '', 'label': 'Songs'}]}

    class Store:
        def get(self, key, default=None):
            return state.get(key, default)

        def save(self, key, value):
            state[key] = value
    music_library.close()
    monkeypatch.setattr(music_library, 'db_path', lambda: tmp_path / 'index.db')
    monkeypatch.setattr(music_library, '_store', lambda: Store())
    music_library.scan()
    yield music_library
    music_library.close()


class FakeDoor:
    """A speaker that takes sound as fast as it is written, up to `limit` seconds, and hears what it is told to."""
    limit0, heard0 = 1e9, 0.0                   # what a new speaker starts with (a test may set these on the class it is handed)

    def __init__(self, device, channels=1):
        self.id, self.label, self.location = device, device, ''
        self.rate, self.channels, self.glass = 16000, channels, None
        self.written, self.heard = 0.0, self.heard0
        self.limit = self.limit0
        self.log, self.stopped, self.pressed = [], None, None
        self._cut = threading.Event()

    def open(self, who, on_stop=None, on_press=None, places=None):
        self.stopped, self.pressed = on_stop, on_press
        self.log.append(('open', who))

    def write(self, pcm):
        while self.written >= self.limit:
            if self._cut.wait(0.01):
                return False
        if self._cut.is_set():
            return False
        self.written += len(pcm) / (2 * self.channels) / self.rate
        return True

    def drain(self):
        self.heard = self.written
        return not self._cut.is_set()

    def played(self):
        return min(self.heard, self.written)

    def clear(self):
        self.written, self.heard = 0.0, self.heard0
        self._cut.clear()
        self.log.append(('clear',))

    def cut(self):
        self._cut.set()

    def rest(self):
        pass

    def name(self, places):
        self.places = places

    def show(self, fn):
        pass

    def volume(self, value):
        self.log.append(('volume', value))
        return f'volume {value}', True

    def close(self):
        self.log.append(('close',))


@pytest.fixture
def speakers(monkeypatch):
    """core's sound doors, faked: {device id: FakeDoor} of every door a player opened."""
    from core.devices import sound
    made = {}

    class Door(FakeDoor):
        pass
    made['class'] = Door

    def door(device_id):
        made[device_id] = Door(device_id)
        return made[device_id]
    monkeypatch.setattr(sound, 'door', door)
    return made


@pytest.fixture
def player(lib, speakers, monkeypatch):
    p = music_player.Player()
    monkeypatch.setattr(p, '_told', lambda: setattr(p, 'n', p.n + 1))     # no event bus in a test
    yield p
    p.stop()


def until(fn, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.01)
    return bool(fn())


def load(name):
    spec = importlib.util.spec_from_file_location(f'music_test_{name}', ROOT / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
