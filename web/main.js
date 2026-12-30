// web/main.js - the music's voice in a browser. Loaded once with the page, so the song outlives
// every view: the player's own page is only a remote.
//
// The SERVER holds the queue and what plays. When the music's output is "browser", an open Sapphire
// page plays the file itself and says where it is (POST beat). ONE page has the music: the one a
// person pressed play on, else the first to say so; the others stay silent and look again now and
// then, so a page that is closed or reloaded hands the music on. A change on the server (her tool,
// the player's page, a board) arrives as the event `music_changed`.
import { on } from '/static/core/event-bus.js';

const API = '/api/plugin/music/';
const TAB = Math.random().toString(36).slice(2, 12);
const BEAT_MS = 5000;
const LOOK_MS = 25000;          // a page that does not have the music looks again this often while it plays elsewhere

let audio = null, cur = null, moved = -1, state = null, timer = null, look = null, blocked = false, busy = false, again = false;
let volume = Math.max(0, Math.min(1, parseFloat(localStorage.getItem('music-volume') ?? '1') || 0));

const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || '';

async function post(path, body) {
    const r = await fetch(API + path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf()},
                                       body: JSON.stringify(body || {})});
    return r.ok ? r.json() : null;
}

function tell(s) {
    state = s;
    window.dispatchEvent(new CustomEvent('music-state', {detail: {...s, mine: s.tab === TAB, blocked, tabId: TAB}}));
}

// Where this page is in the song it plays. `moved` is the last jump it followed: the server takes no
// place said from before a newer one. `playing` is the truth of the <audio>, not a hope.
function beat(extra) {
    if (!audio || !cur) return Promise.resolve(null);
    return post('beat', {tab: TAB, id: cur, t: audio.currentTime || 0, moved, playing: !audio.paused && !blocked, ...extra})
        .catch(() => null);
}

function ensure() {
    if (audio) return audio;
    audio = new Audio();
    audio.preload = 'auto';
    audio.volume = volume;
    audio.addEventListener('ended', () => beat({ended: true}).then(apply));     // (the timer says it again if this one is lost)
    audio.addEventListener('error', () => {         // a format this browser does not play: said, and the queue goes on
        if (!cur || !audio.getAttribute('src')) return;
        console.warn('[Music] this browser could not play the song');
        beat({failed: true}).then(apply);
    });
    if ('mediaSession' in navigator) {              // the keyboard's media keys, a headset's button, a phone's lock screen
        const act = a => () => post('do', {action: a, tab: TAB}).then(sync);
        navigator.mediaSession.setActionHandler('play', act('play'));
        navigator.mediaSession.setActionHandler('pause', act('pause'));
        navigator.mediaSession.setActionHandler('nexttrack', act('next'));
        navigator.mediaSession.setActionHandler('previoustrack', act('back'));
    }
    return audio;
}

function pill(show) {
    let el = document.getElementById('music-blocked');
    if (!show) { el?.remove(); return; }
    if (el) return;
    el = document.createElement('button');
    el.id = 'music-blocked';
    el.textContent = '🎵 Press to start the music';
    el.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:9999;padding:10px 18px;' +
        'border-radius:999px;border:1px solid var(--border);background:var(--bg-secondary,#1b1e27);color:var(--text);cursor:pointer;font-size:15px';
    el.onclick = () => { blocked = false; pill(false); sync(); };       // through the server: paused there is paused here
    document.body.appendChild(el);
}

function quiet() {
    if (audio && !audio.paused) audio.pause();
    clearInterval(timer); timer = null;
    pill(false);
}

function tick() {
    if (!audio || !cur) return;
    if (audio.ended) beat({ended: true}).then(apply);       // said until the server has heard it
    else beat().then(apply);                                // (paused too: the page still has the music)
}

function apply(s) {
    if (!s) return;
    clearTimeout(look); look = null;
    const track = s.track;
    if (!s.remote || !track) { quiet(); cur = null; tell(s); return; }
    if (s.tab && s.tab !== TAB) {                   // another page has the music
        quiet(); cur = null;
        if (!s.paused) look = setTimeout(sync, LOOK_MS);    // ... and if that page is gone, this one takes it
        tell(s);
        return;
    }
    const a = ensure();
    if (cur !== track.id) {
        cur = track.id;
        a.src = API + 'file/' + encodeURIComponent(cur);
        if (s.t > 1) a.currentTime = s.t;
        moved = s.moved;
    } else if (s.moved !== moved) {                 // a jump asked somewhere (her tool, the page's bar, the same song again)
        moved = s.moved;
        try { a.currentTime = s.t; } catch (e) { /* not loaded yet */ }
    }
    if ('mediaSession' in navigator && window.MediaMetadata) {
        navigator.mediaSession.metadata = new MediaMetadata({title: track.title || '', artist: track.artist || '', album: track.album || '',
            artwork: [{src: API + 'cover/' + encodeURIComponent(track.id)}]});
    }
    if (s.paused) {
        if (!a.paused) a.pause();
        blocked = false; pill(false);
    } else if (a.paused && !a.ended && !blocked) {
        a.play().then(() => { blocked = false; pill(false); beat(); })      // said at once: her tool waits to hear it plays
            .catch(e => {
                if (e && e.name === 'NotAllowedError') { blocked = true; pill(true); tell(state || s); }    // no click on this page yet
            });
    }
    if (!timer) timer = setInterval(tick, BEAT_MS);
    tell(s);
}

async function sync() {
    if (busy) { again = true; return; }
    busy = true;
    try {
        const r = await fetch(API + 'state');
        if (r.status === 404) { quiet(); cur = null; }      // the plugin was switched off
        else if (r.ok) {                                    // (anything else, a busy server: what plays plays on)
            let s = await r.json();
            if (s.remote && s.track && (!s.tab || s.tab === TAB)) {
                // This page's place is said only when it really plays this song and has followed every jump:
                // otherwise it only says it is here (a seek was undone by the old place said right after it).
                const here = audio && cur === s.track.id && s.moved === moved && !audio.paused;
                const mine = await (here ? beat() : post('beat', {tab: TAB, id: '', playing: false}));
                if (mine) s = mine;
            }
            apply(s);
        }
    } catch (e) { /* signed out, or the server is away: the next word from it brings this back */ }
    busy = false;
    if (again) { again = false; sync(); }
}

window.sapphireMusic = {
    tab: TAB,
    state: () => state,
    sync,
    volume(v) {
        if (v === undefined) return volume;
        volume = Math.max(0, Math.min(1, v));
        localStorage.setItem('music-volume', String(volume));
        if (audio) audio.volume = volume;
        return volume;
    },
    at: () => (audio && cur ? audio.currentTime : null),
};

export default {
    init() {
        on('music_changed', sync);
        on('bus_connected', sync);                  // what was missed while the line was down (a sleep, a restart)
        window.addEventListener('storage', e => {   // the volume set on another page of this browser
            if (e.key !== 'music-volume') return;
            volume = Math.max(0, Math.min(1, parseFloat(e.newValue ?? '1') || 0));
            if (audio) audio.volume = volume;
        });
        window.addEventListener('pagehide', () => { // this page goes: the next one to say so has the music
            if (!state?.remote || state.tab !== TAB) return;
            try {
                fetch(API + 'beat', {method: 'POST', keepalive: true, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf()},
                                     body: JSON.stringify({tab: TAB, leave: true})});
            } catch (e) { /* closing anyway */ }
        });
        sync();
    },
};
