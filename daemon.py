# daemon.py - no thread that stays. start() adds the music device once, hears the wake word's stop,
# brings back the queue a restart ended and reads the folders again. stop() (the plugin is unloaded,
# reloaded, or Sapphire shuts down) keeps the queue, stops the music and gives the speaker back: a
# player left running would go on streaming from the old code, with no page able to stop it.
import sys
from pathlib import Path

_PLUGIN_ROOT = str(Path(__file__).absolute().parent)          # .absolute(), never .resolve()
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)


NAMES = ('music', 'music-player', 'music-2', 'music-3')      # the device's name: the first that is free


def _add_device(plugin_loader):
    """The player is ONE device, and the plugin adds it once: a person who removes it keeps it removed.
    On its own thread, a few tries: enabled while Sapphire runs, this plugin is not yet "loaded" when
    start() is called, and the engine takes no device for a plugin that is off."""
    import logging
    import time
    log = logging.getLogger('music')
    try:
        from core.devices import engine
        state = plugin_loader.get_plugin_state('music')
        if state.get('device_added') or engine.refusal():       # (a hosted Sapphire has no devices)
            return
        why = ''
        for _ in range(10):
            if any(p.get('driver') == 'music' for row in engine.rows().values() for p in row.get('parts', [])):
                break
            try:
                engine.add(next((n for n in NAMES if n not in engine.rows()), NAMES[0]), 'Music', 'music')
                break
            except Exception as e:
                why = str(e)
                time.sleep(2)
        else:
            log.warning(f"[MUSIC] its device was not added: {why}. Add it under System > Devices (Music player).")
            return
        state.save('device_added', True)
    except Exception as e:
        log.warning(f"[MUSIC] its device was not added: {e}")


def start(plugin_loader, settings):
    import threading
    threading.Thread(target=_add_device, args=(plugin_loader,), name='music-device', daemon=True).start()
    try:
        import music_player
        from core.devices import sound
        sound.listen(music_player.heard_here)
    except Exception:
        pass
    try:                                        # the queue a restart ended is back, paused where it was
        import music_library
        import music_player
        music_player.player().restore(plugin_loader.get_plugin_state('music').get('queue'), music_library.songs())
    except Exception as e:
        import logging
        logging.getLogger('music').info(f"[MUSIC] the queue was not brought back: {e}")
    try:
        import music_library
        music_library.scan_soon()               # what changed in the folders since the last run
    except Exception:
        pass
    return None


def stop():
    try:
        import music_player
        from core.plugin_loader import plugin_loader
        plugin_loader.get_plugin_state('music').save('queue', music_player.player().kept())
    except Exception:
        pass
    try:
        import music_player
        music_player.player().stop()
        from core.devices import sound
        sound.listen(None, was=music_player.heard_here)
    except Exception:
        pass
    try:
        import music_library
        music_library.close()
    except Exception:
        pass
