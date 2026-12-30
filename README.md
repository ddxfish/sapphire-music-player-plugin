# Music

A music player Sapphire can use. Your own songs, from folders on the Sapphire
machine or on a NAS, played on a speaker in the house, on the Sapphire
machine's own speakers, or in the browser.

## Requirements

- Sapphire 2.18.4 or newer (the sound door, `core/devices/sound.py`). On an
  older Sapphire only the browser plays.
- The `av` package (PyAV). Settings > Plugins offers Install.

Not shown on hosted Sapphire: it plays on the speakers of a house, from the
disks of the machine.

## What you get

- **A device named `music`** in System > Devices, added by the plugin. It is a
  hub: one thing is the player, the others are the speakers it can play on.
- **A page** under Apps: what plays, where, a search over your songs, the
  queue, and the folders your songs are read from.
- **A card on a board's glass** while a song plays there: the cover, the song,
  who it is by, how far it is. Tap it and the board's seven places name the
  player's buttons: Next, Back, Vol +, Vol -, Stop, Talk, Pause.

## How she uses it

She has no music tools of her own. The player is a device, so it rides
`device_action`, and a speaker is named in `part`:

```
device_action(device="music", action="find", value="sublime")
device_action(device="music", action="play", value="40oz to freedom", part="bedroom")
device_action(device="music", action="pause")
device_action(device="music", action="now")
```

| Thing | Actions |
|---|---|
| the player | `find`, `now`, `pause`, `resume`, `next`, `back`, `stop` |
| a speaker | `play` (a song, an album, an artist or a playlist; no value moves the music there), `volume` |

`play` takes plain words: every word has to be in the song's title, artist,
album, genre or path. Words no tag has ("1977 by Ana Tijoux", "some Sublime",
"the album ...") are forgiven. A playlist is played by its name.

Device actions are not used from a private chat (core's rule for every
device), so she cannot start music from one.

## The page

The queue IS the playlist. Build it, name it, save it.

| On the page | What it does |
|---|---|
| Click a song | Plays it. With an empty queue its album follows it; with a queue you built, the song goes in after the one playing and the queue is kept |
| ＋ on a song | Adds it to the end of the queue |
| ＋ Add these to the queue | Adds every song the search lists |
| ✕ on a queue row | Takes that song out. The one playing: the next one plays |
| Shuffle | A new order. The song that plays stays, and is first |
| Clear | Stops the music and empties the queue |
| The name, ▾, Save, 🗑 | ▾ lists your playlists: picking one makes it the queue. Save keeps the queue under the name (over one of the same name). 🗑 deletes the named playlist; the queue stays |

Taking a song out, or shuffling, does not interrupt the song that plays. The
queue, its place and its name are kept over a clean restart of Sapphire and
come back paused (a crash loses the queue; a saved playlist is never lost).

## Waking you with music

A scheduled **Device** task (Triggers > new task > Device) runs one action
with no model in the loop:

| Field | Value |
|---|---|
| Device | `music` |
| Part | the speaker, e.g. `bedroom` |
| Action | `play` |
| Value | a song, an album or a playlist |

## Stopping it

**The wake word is the stop.** Said over the music, the music pauses and
stays paused until someone asks for it again.

| Where it plays | What stops it |
|---|---|
| A board | Its wake word, its button, a tap on the glass (Pause or Stop), the speaker's own `stop`, the page |
| This machine's speakers | The wake word heard on this machine, the page, her tool |
| The browser | The page, the keyboard's media keys, the wake word heard on this machine |

The Sapphire machine's own microphone has no echo cancelling on its wake
word, so loud music from its own speakers can drown the wake word out. A
board cancels its own speaker and is the better alarm clock.

## Where it plays

| Output | Sound |
|---|---|
| A satellite board (firmware 1.1.0+) | Mono at the board's rate (16 or 24 kHz): a clock radio, not a hi-fi |
| This computer | Stereo at the sound card's rate |
| Browser | The file itself, as the browser plays it |

One queue, one speaker at a time. Playing on another speaker moves the music
there, from where it was.

In the browser, ONE Sapphire page has the music: the one you pressed play on,
else the first to answer. Other open pages stay silent, and take over within
half a minute when that page is closed. A browser lets a page play sound only
after one click on it: a button at the foot of the page says so. A song the
browser cannot play (see Formats) is skipped, and the page says so.

A room's name works where a speaker's does when the room has one speaker:
"play it in the bedroom".

## Your songs

The page's "Where your songs are" lists the folders. Your own `Music` folder
is there to begin with. Add a folder of the Sapphire machine by its path, or
a folder on a NAS (add the share once under System > Devices with the Network
shares plugin, then pick it here).

Songs are read in place and never copied or changed. An index
(`user/plugin_state/music_index.db`) keeps what each file's tags say, so a
big library is read once and a rescan only opens files that changed. It
holds titles and paths, never the sound.

Formats, on a speaker or this computer: FLAC, MP3, Ogg, Opus, M4A/AAC, WAV,
AIFF, WMA, APE, WavPack (what FFmpeg reads, through PyAV). In the browser:
only what the browser itself plays, which is FLAC, MP3, Ogg, Opus, M4A/AAC
and WAV in most.

A folder that is empty at a scan (a drive that is not plugged in) keeps the
songs it had. A folder's songs are forgotten when you take the folder away.

## What she and others can see

- **Song names go where the chat's model is.** What she reads when she looks
  for a song is its title, artist and album, and for a song with no tags its
  file and folder names. In a chat whose model is in the cloud, those go to
  that provider. Add folders of music, not a whole home folder or a folder of
  recordings.
- **One player for the house.** Everyone signed in to this Sapphire sees and
  controls the same queue and playlists.
- **To a board, over your WiFi.** Songs and the now-playing card travel the
  way her voice does: the request is signed, the sound and the picture are
  not encrypted.
- **In a browser**, the song and its cover show where that device shows
  media: a lock screen, the media keys' overlay, a car's display.
- **On disk.** The index and the playlists (`user/plugin_state/music_index.db`)
  and the folders and the last queue (`music.json`) are plain files, and ride
  Sapphire's backups. The plugin's own log lines name no song at their usual
  level; the result line of a scheduled task (Sapphire's own) names the one
  it played.
- The plugin makes no request to the internet.

## Not yet

- Finding "AC/DC" by typing "acdc".
- A speaker that is renamed under System > Devices is a new speaker to the
  player: tick it again, and name it again in a scheduled task.
- Music on a board whose screen is off, or that has none.
- A question asked with Talk on a board's glass checks speech-to-text against
  the chat that is open, not the board's own chat (the same in Movie Night).
- A volume ceiling, and an alarm that starts quiet and rises.
- Fetching a song from the internet.
- Two speakers at once.

## Tests

From the plugin's folder, with Sapphire's folder on the Python path:

```
PYTHONPATH=/path/to/sapphire python -m pytest -p no:cacheprovider --rootdir=. --confcutdir=. tests
```

On Windows: `set PYTHONPATH=C:\path\to\sapphire` (cmd) or
`$env:PYTHONPATH='C:\path\to\sapphire'` (PowerShell), then the `python -m
pytest ...` part.

## What it uses

| What | From | License |
|---|---|---|
| av (PyAV) | PyPI, installed by pip (Settings > Plugins offers it) | BSD-3 (PyAV itself); its PyPI wheels bundle a build of FFmpeg with GPL parts (x264, x265). Fetched by pip, never shipped here |
| Pillow (and its built-in Aileron font, CC0), numpy, soundfile, sounddevice | already part of Sapphire | MIT-CMU / BSD-3 / BSD-3 / MIT |

This plugin ships no songs, pictures, fonts or sounds; the tests make their
own tones.

## License

This plugin's own code: MIT (`LICENSE`). PyAV and the FFmpeg in its wheels
keep their own licenses (table above). Parts are adapted from the Movie Night
plugin (same authors, MIT).
