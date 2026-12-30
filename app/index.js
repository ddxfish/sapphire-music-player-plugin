// app/index.js - the player's page. It is a remote: the server holds the queue and what plays, and
// the sound comes out of a speaker in the house or of this browser (web/main.js, which outlives
// this page). What changes anywhere arrives as the window event `music-state`.
const API = '/api/plugin/music/';
const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || '';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const clock = s => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };

const CSS = `
.mu-page { flex: 1; min-width: 0; min-height: 0; height: 100%; overflow-y: auto; box-sizing: border-box; }
.mu { max-width: 1100px; margin: 0 auto; padding: 16px; color: var(--text); display: flex; flex-direction: column; gap: 14px; }
.mu-now { display: flex; gap: 16px; align-items: center; padding: 14px; border: 1px solid var(--border); border-radius: 14px; background: var(--bg-secondary, transparent); }
.mu-cover { width: 112px; height: 112px; border-radius: 10px; object-fit: cover; background: var(--border); flex: none; }
.mu-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.mu-title { font-size: 1.35em; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mu-by { color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mu-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.mu-btn { border: 1px solid var(--border); background: transparent; color: var(--text); border-radius: 999px; min-width: 42px; height: 42px; font-size: 18px; cursor: pointer; }
.mu-btn:hover { border-color: var(--accent); }
.mu-btn.big { min-width: 52px; height: 52px; font-size: 22px; background: var(--accent); color: var(--bg); border-color: var(--accent); }
.mu-bar { flex: 1; min-width: 140px; height: 8px; border-radius: 4px; background: var(--border); cursor: pointer; position: relative; }
.mu-bar > i { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 4px; background: var(--accent); }
.mu-time { font-size: var(--font-sm); color: var(--text-muted); font-variant-numeric: tabular-nums; }
.mu-side { display: flex; flex-direction: column; gap: 8px; align-items: flex-end; flex: none; }
.mu-side select, .mu-search { background: var(--bg); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; font-size: 1em; }
.mu-search { width: 100%; box-sizing: border-box; }
.mu-note { font-size: var(--font-sm); color: var(--text-muted); }
.mu-warn { color: var(--color-warning, #e0a040); }
/* minmax(0, ...): a column is its share of the page and no wider, whatever a long title would like (the songs take 60%) */
.mu-cols { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 14px; }
@media (max-width: 760px) { .mu-cols { grid-template-columns: 1fr; } .mu-now { flex-wrap: wrap; } .mu-side { align-items: stretch; width: 100%; } }
.mu-box { border: 1px solid var(--border); border-radius: 14px; padding: 10px; min-height: 120px; min-width: 0; }
.mu-box h3 { margin: 2px 6px 8px; font-size: 1em; color: var(--text-muted); font-weight: 600; }
.mu-list { display: flex; flex-direction: column; max-height: 56vh; overflow: auto; }
.mu-song { display: flex; align-items: center; gap: 8px; padding: 7px 8px; border-radius: 8px; cursor: pointer; }
.mu-song:hover { background: var(--border); }
.mu-song.on { color: var(--accent); }
/* a song is two lines: its name, and under it who it is by and its album. Each is cut with an ellipsis; the
   time and the buttons keep their own width at the right */
.mu-song .t { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.mu-song .n, .mu-song .a { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mu-song .a { color: var(--text-muted); font-size: var(--font-sm); }
.mu-song .d { flex: none; color: var(--text-muted); font-size: var(--font-sm); font-variant-numeric: tabular-nums; }
.mu-song button { flex: none; border: 0; background: transparent; color: var(--text-muted); cursor: pointer; font-size: 16px; padding: 2px 6px; }
.mu-song button:hover { color: var(--accent); }
.mu-btn.mu-text { font-size: 14px; padding: 0 14px; height: 36px; white-space: nowrap; }
.mu-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 0 2px 8px; min-width: 0; }
.mu-head h3 { margin: 2px 6px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mu-head > span, .mu-head > button { flex: none; }
.mu-pl { position: relative; }
.mu-pl .mu-search { flex: 1; min-width: 0; width: auto; }
.mu-menu { position: absolute; z-index: 20; top: 42px; left: 0; right: 0; max-height: 280px; overflow: auto; background: var(--bg); border: 1px solid var(--border); border-radius: 10px; padding: 4px; box-shadow: 0 8px 24px rgba(0,0,0,.35); }
.mu-menu[hidden] { display: none; }
.mu-line { display: flex; align-items: center; gap: 8px; padding: 6px 8px; }
.mu-line .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mu-line button { border: 0; background: transparent; color: var(--text-muted); cursor: pointer; font-size: 15px; }
.mu-line button:hover { color: var(--accent); }
`;

export function render(container) {
    let state = null, outs = [], songs = [], more = false, at = 0, stamp = 0, alive = true, findTimer = null, volTimer = null, shownName = null;
    const vols = new Map();         // the volume last set on each speaker from this page
    let out = localStorage.getItem('music-output') || 'browser';

    // The page scrolls by itself: the Apps grid gives an app a box that scrolls, a pinned app's view does not.
    container.innerHTML = `<style>${CSS}</style><div class="mu-page"><div class="mu">
      <div class="mu-now">
        <img class="mu-cover" alt="">
        <div class="mu-main">
          <div><div class="mu-title">Nothing is playing</div><div class="mu-by"></div></div>
          <div class="mu-row">
            <button class="mu-btn" data-do="back" title="Back">⏮</button>
            <button class="mu-btn big" data-do="toggle" title="Play or pause">▶</button>
            <button class="mu-btn" data-do="next" title="Next">⏭</button>
            <span class="mu-time" data-el="at">0:00</span>
            <div class="mu-bar"><i style="width:0"></i></div>
            <span class="mu-time" data-el="dur">0:00</span>
          </div>
          <div class="mu-note" data-el="note"></div>
        </div>
        <div class="mu-side">
          <label class="mu-note">Plays on <select data-el="out"></select></label>
          <label class="mu-note">Volume <input type="range" min="0" max="100" step="5" data-el="vol"></label>
        </div>
      </div>
      <input class="mu-search" type="search" data-el="q" placeholder="Search your songs: a title, an artist, an album">
      <div class="mu-cols">
        <div class="mu-box">
          <div class="mu-head"><h3 data-el="count">Songs</h3><button class="mu-btn mu-text" data-addall title="Put every song listed here at the end of the queue">＋ Add these to the queue</button></div>
          <div class="mu-list" data-el="songs"></div></div>
        <div class="mu-box">
          <div class="mu-head mu-pl">
            <input class="mu-search" data-el="plname" placeholder="Playlist name" maxlength="80" autocomplete="off">
            <button class="mu-btn mu-text" data-pick title="Your playlists">▾</button>
            <button class="mu-btn mu-text" data-save title="Save the queue as this playlist">Save</button>
            <button class="mu-btn mu-text" data-trash title="Delete this playlist (the queue stays)">🗑</button>
            <div class="mu-menu" data-el="lists" hidden></div>
          </div>
          <div class="mu-head"><h3 data-el="qcount">Queue</h3>
            <span><button class="mu-btn mu-text" data-do="shuffle" title="A new order; the song that plays stays">Shuffle</button>
            <button class="mu-btn mu-text" data-do="clear" title="Stop the music and empty the queue">Clear</button></span></div>
          <div class="mu-list" data-el="queue"></div></div>
      </div>
      <div class="mu-box"><h3>Where your songs are</h3><div data-el="srcs"></div>
        <div class="mu-row" style="margin:8px 6px 2px"><select data-el="dev" class="mu-search" style="width:auto"></select>
        <input class="mu-search" style="flex:1;width:auto" data-el="path" placeholder="A folder: /home/you/Music or C:\\Users\\you\\Music">
        <button class="mu-btn mu-text" data-addsrc>Add</button><button class="mu-btn mu-text" data-rescan>Rescan</button></div></div>
      </div></div>`;
    const $ = sel => container.querySelector(sel);
    const el = name => container.querySelector(`[data-el="${name}"]`);

    async function call(path, body) {
        try {
            const r = await fetch(API + path, body === undefined ? {} : {method: 'POST', body: JSON.stringify(body),
                headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf()}});
            const j = await r.json();
            if (!r.ok) { note(j.error || `It did not work (${r.status}).`, true); return null; }
            return j;
        } catch (e) { note('Sapphire did not answer.', true); return null; }
    }
    function note(text, warn) {
        const n = el('note');
        if (!alive || !n) return;
        n.textContent = text || ''; n.classList.toggle('mu-warn', !!warn);
    }
    async function act(body) {      // (`tab`: the page a person pressed play on is the one that plays it)
        const s = await call('do', {...body, tab: window.sapphireMusic?.tab});
        if (s && s.queue) paint(s);
        window.sapphireMusic?.sync();
    }

    function paint(s) {
        if (!alive || !s) return;
        const was = state?.track?.id;
        state = s; at = s.t || 0; stamp = performance.now();
        const t = s.track;
        $('.mu-title').textContent = t ? t.title : 'Nothing is playing';
        $('.mu-by').textContent = t ? [t.artist, t.album].filter(Boolean).join(' · ') : 'Pick a song below.';
        const cover = $('.mu-cover');
        if (t?.id !== was) { cover.style.visibility = t ? 'visible' : 'hidden'; if (t) cover.src = API + 'cover/' + encodeURIComponent(t.id); }
        cover.onerror = () => { cover.style.visibility = 'hidden'; };
        $('[data-do="toggle"]').textContent = s.paused ? '▶' : '⏸';
        el('dur').textContent = clock(t?.dur);
        if (s.on && s.on !== out && !s.paused && outs.some(o => o.id === s.on)) { out = s.on; paintOuts(); }   // it plays there (paused, the picker is the person's)
        if (s.error) note(s.error, true);
        else if (s.blocked) note('This browser needs one click before it may play sound: press the button at the foot of the page.', true);
        else if (s.remote && s.tab && !s.mine && !s.paused) note('Playing in another Sapphire page.');
        else if (s.remote && !s.paused && t && !s.heard) note('Waiting for a page to play it.');
        else note(s.on && t ? `${s.paused ? 'Paused' : 'Playing'} on ${label(s.on)}` : '');
        const q = s.queue || [];
        el('queue').innerHTML = q.map((x, i) => `<div class="mu-song ${i === s.index ? 'on' : ''}" data-jump="${i}">
            <span class="t"><span class="n" title="${esc(x.title)}">${i === s.index ? '♪ ' : ''}${esc(x.title)}</span>
            <span class="a">${esc([x.artist, x.album].filter(Boolean).join(' · '))}</span></span><span class="d">${clock(x.dur)}</span>
            <button data-remove="${i}" title="Take it out of the queue">✕</button></div>`).join('')
            || '<div class="mu-note" style="padding:8px">Empty. Click a song, or add the ones listed.</div>';
        el('qcount').textContent = q.length ? `Queue · ${q.length} song${q.length === 1 ? '' : 's'} · ${clock(q.reduce((n, x) => n + (x.dur || 0), 0))}` : 'Queue';
        const name = el('plname');
        if (s.name !== shownName && document.activeElement !== name) { name.value = s.name || ''; shownName = s.name; }
        tick();
    }
    function tick() {
        if (!alive || !state) return;
        const t = state.track;
        let now = at;
        if (t && !state.paused) {
            const mine = state.mine ? window.sapphireMusic?.at() : null;
            now = mine != null ? mine : at + (performance.now() - stamp) / 1000;
        }
        now = Math.min(now, t?.dur || now);
        el('at').textContent = clock(now);
        $('.mu-bar > i').style.width = t?.dur ? `${Math.min(100, 100 * now / t.dur)}%` : '0';
    }
    const label = id => (outs.find(o => o.id === id) || {}).label || id;
    function paintOuts() {
        el('out').innerHTML = outs.map(o => `<option value="${esc(o.id)}" ${o.id === out ? 'selected' : ''}>${esc(o.label)}${o.room ? ' (' + esc(o.room) + ')' : ''}</option>`).join('');
        el('vol').value = out === 'browser' ? Math.round((window.sapphireMusic?.volume() ?? 1) * 100) : (vols.get(out) ?? 50);
    }
    function paintSongs() {
        el('count').textContent = more ? `The first ${songs.length} songs (search to narrow)` : `${songs.length} song${songs.length === 1 ? '' : 's'}`;
        el('songs').innerHTML = songs.map(t => `<div class="mu-song" data-id="${esc(t.id)}">
            <span class="t"><span class="n" title="${esc(t.title)}">${esc(t.title)}</span>
            <span class="a">${esc([t.artist, t.album].filter(Boolean).join(' · '))}</span></span>
            <span class="d">${clock(t.dur)}</span><button data-add="${esc(t.id)}" title="Add to the queue">＋</button></div>`).join('')
            || '<div class="mu-note" style="padding:8px">No song here fits. Songs are read from your Music folder.</div>';
    }
    let libTimer = null;
    async function lib(got) {
        const j = got || await call('library');
        if (!j || !alive) return;
        el('srcs').innerHTML = (j.sources || []).map(x => `<div class="mu-line"><span class="t" title="${esc(x.path)}">${esc(x.label)}
            <span class="a mu-note"> · ${x.why ? `<span class="mu-warn">${esc(x.why)}</span>` : `${x.songs} song${x.songs === 1 ? '' : 's'}`} · ${esc(x.device ? x.device + ':' : '')}${esc(x.path)}</span></span>
            <button data-rmsrc="${esc(x.id)}" title="Take this folder away (the files stay)">✕</button></div>`).join('')
            || '<div class="mu-note" style="padding:8px">No folder yet. Add one below.</div>';
        if (j.scanning) el('srcs').innerHTML += `<div class="mu-note" style="padding:4px 8px">Reading the folders… ${j.read} new so far</div>`;
        el('lists').innerHTML = (j.playlists || []).map(x => `<div class="mu-song" data-playlist="${esc(x.name)}">
            <span class="t"><span class="n">${esc(x.name)}</span></span><span class="d">${x.songs} song${x.songs === 1 ? '' : 's'}</span></div>`).join('')
            || '<div class="mu-note" style="padding:8px">No playlist yet. Build a queue, name it, press Save.</div>';
        const dev = el('dev');
        if (!dev.options.length || dev.options.length !== (j.devices || []).length + 1)
            dev.innerHTML = '<option value="">This machine</option>' + (j.devices || []).map(d => `<option value="${esc(d.id)}">${esc(d.label)}</option>`).join('');
        clearTimeout(libTimer);
        if (j.scanning) libTimer = setTimeout(() => lib(), 1500);
        else if (lib.was) find(el('q').value);          // a scan just ended: the list is new
        lib.was = j.scanning;
    }
    async function del(path) {
        try {
            const r = await fetch(API + path, {method: 'DELETE', headers: {'X-CSRF-Token': csrf()}});
            const j = await r.json();
            if (r.ok) { lib(j); if (path.startsWith('sources/')) find(el('q').value); return true; }
            note(j.error || 'It did not work.', true);
        } catch (e) { note('Sapphire did not answer.', true); }
        return false;
    }

    async function find(q) {
        const j = await call('find?q=' + encodeURIComponent(q || ''));
        if (j && alive) { songs = j.songs || []; more = !!j.more; paintSongs(); }
    }

    // On the page's own element, which goes with it: the host element is kept by a pinned app, and a
    // listener there would be added again at every visit (Next skipped two songs, scouts 2026-12-30).
    $('.mu-page').addEventListener('click', e => {
        const b = e.target.closest('[data-do]');
        if (b) {
            const what = b.dataset.do;
            if (what === 'toggle') act(state?.paused ? {action: 'play', on: out} : {action: 'pause'});
            else act({action: what});
            return;
        }
        const add = e.target.closest('[data-add]');
        if (add) { e.stopPropagation(); act({action: 'add', id: add.dataset.add}); return; }
        const song = e.target.closest('[data-id]');
        if (song) { act({action: 'play', id: song.dataset.id, album: true, on: out}); return; }
        const menu = el('lists');
        if (e.target.closest('[data-pick]')) { menu.hidden = !menu.hidden; return; }
        const pl = e.target.closest('[data-playlist]');
        if (pl) {                                    // the queue IS that playlist from here
            menu.hidden = true;
            el('plname').value = pl.dataset.playlist; shownName = pl.dataset.playlist;
            act({action: 'load', playlist: pl.dataset.playlist});
            return;
        }
        menu.hidden = true;
        const rm = e.target.closest('[data-remove]');
        if (rm) { e.stopPropagation(); act({action: 'remove', index: +rm.dataset.remove}); return; }
        const rs = e.target.closest('[data-rmsrc]');
        if (rs) { del('sources/' + encodeURIComponent(rs.dataset.rmsrc)); return; }
        if (e.target.closest('[data-addall]')) {
            if (songs.length) act({action: 'add', ids: songs.map(t => t.id)});
            return;
        }
        if (e.target.closest('[data-save]')) {
            const name = el('plname').value.trim().replace(/\s+/g, ' ');
            if (!name) { note('Give the playlist a name first.', true); el('plname').focus(); return; }
            el('plname').value = name;
            if (!state?.queue?.length) { note('The queue is empty: there is nothing to save.', true); return; }
            call('playlists', {name}).then(j => { if (j) { shownName = name; note(`Saved as "${name}".`); lib(j); } });
            return;
        }
        if (e.target.closest('[data-trash]')) {
            const name = el('plname').value.trim().replace(/\s+/g, ' ');
            if (!name) { note('Name the playlist to delete (pick it from the list).', true); return; }
            if (!window.confirm(`Delete the playlist "${name}"? The queue and your songs stay.`)) return;
            del('playlists/' + encodeURIComponent(name)).then(ok => { if (ok && alive) { el('plname').value = ''; shownName = ''; } });
            return;
        }
        if (e.target.closest('[data-addsrc]')) {
            call('sources', {path: el('path').value, device: el('dev').value}).then(j => { if (j) { el('path').value = ''; lib(j); } });
            return;
        }
        if (e.target.closest('[data-rescan]')) { call('rescan', {}).then(() => setTimeout(() => lib(), 400)); return; }
        const jump = e.target.closest('[data-jump]');
        if (jump) { act({action: 'jump', index: +jump.dataset.jump, on: out}); return; }
        const bar = e.target.closest('.mu-bar');
        if (bar && state?.track?.dur) {
            const r = bar.getBoundingClientRect();
            act({action: 'seek', to: String(Math.round(state.track.dur * (e.clientX - r.left) / r.width))});
        }
    });
    el('out').addEventListener('change', e => {
        out = e.target.value;
        localStorage.setItem('music-output', out);
        paintOuts();
        if (state?.track && !state.paused) act({action: 'play', on: out});      // the music moves there
    });
    el('vol').addEventListener('input', e => {
        const v = +e.target.value;
        if (out === 'browser') { window.sapphireMusic?.volume(v / 100); return; }
        vols.set(out, v);
        clearTimeout(volTimer);
        volTimer = setTimeout(() => call('do', {action: 'volume', on: out, level: String(v)}), 250);
    });
    el('q').addEventListener('input', e => { clearTimeout(findTimer); findTimer = setTimeout(() => find(e.target.value), 200); });

    const onState = e => paint(e.detail);
    window.addEventListener('music-state', onState);
    const timer = setInterval(tick, 500);
    (async () => {
        const o = await call('outputs');
        if (!alive) return;
        outs = o?.outputs || [{id: 'browser', label: 'This browser', room: ''}];
        if (!outs.some(x => x.id === out)) out = 'browser';
        paintOuts();
        const s = await call('state');
        if (!alive) return;
        if (s) paint({...s, mine: s.tab === window.sapphireMusic?.tab});
        find('');
        lib();
        window.sapphireMusic?.sync();
    })();

    return () => { alive = false; clearInterval(timer); clearTimeout(findTimer); clearTimeout(volTimer); clearTimeout(libTimer); window.removeEventListener('music-state', onState); };
}
