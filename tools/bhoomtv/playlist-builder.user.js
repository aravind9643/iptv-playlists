// ==UserScript==
// @name         BhoomTV M3U Builder
// @namespace    local.playlists
// @version      2.12
// @description  Panel on bhoomtv.org that builds an organized M3U playlist (one group per language) from chosen categories.
// @match        https://bhoomtv.org/*
// @match        https://www.bhoomtv.org/*
// @grant        none
// @updateURL    https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/tools/bhoomtv/playlist-builder.user.js
// @downloadURL  https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/tools/bhoomtv/playlist-builder.user.js
// ==/UserScript==
(function () {
  'use strict';
  if (window.__bhoomBuilder) { window.__bhoomBuilder.show(); return; }

  /* ================= helpers ================= */
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const parse = (h) => new DOMParser().parseFromString(h, 'text/html');
  const abs = (h) => new URL(h, location.origin);
  const STORE = 'bmb-settings-v2';
  const saved = JSON.parse(localStorage.getItem(STORE) || '{}');
  const save = (patch) => localStorage.setItem(STORE, JSON.stringify(Object.assign(saved, patch)));

  /* ================= classification rules =================
     Generated from tools/bhoomtv/rules.json by tools/bhoomtv/sync-builder-rules.py - edit rules.json, then run that script. */
  // RULES-START
  const RULES = {"languages": ["Telugu", "Tamil", "Hindi", "Kannada", "Malayalam", "Bengali", "Marathi", "Gujarati", "Punjabi", "Odia", "Bhojpuri", "Rajasthani", "Nepali", "Sinhala", "Urdu", "English", "Persian"], "preferred_language": "Telugu", "genres": ["News", "Entertainment", "Movies", "Music", "Kids", "Devotional", "Infotainment", "Sports", "Regional"], "min_group_size": 3, "site_categories": {"Telugu TV": ["Telugu", null], "Telugu News": ["Telugu", "News"], "Tamil TV": ["Tamil", null], "Tamil News": ["Tamil", "News"], "Tamil Local TV": ["Tamil", "Regional"], "Hindi TV": ["Hindi", null], "Hindi News": ["Hindi", "News"], "National News": ["Hindi", "News"], "Malayalam TV": ["Malayalam", null], "Malayalam News": ["Malayalam", "News"], "Kannada TV": ["Kannada", null], "Bengali TV": ["Bengali", null], "Marathi TV": ["Marathi", null], "Gujarati TV": ["Gujarati", null], "Punjabi TV": ["Punjabi", null], "Oriya TV": ["Odia", null], "Bhojpuri TV": ["Bhojpuri", null], "Rajasthan TV": ["Rajasthani", null], "Nepali TV": ["Nepali", null], "Sri Lankan TV": ["Sinhala", null], "English TV": ["English", null], "World News": ["English", "News"], "Doordarshan TV": [null, null], "Kids": [null, "Kids"], "Movies": [null, "Movies"], "Music": [null, "Music"], "Sports": [null, "Sports"], "Devotional TV": [null, "Devotional"], "Infotainment": [null, "Infotainment"], "Entertainment": [null, "Entertainment"]}, "doordarshan_default_language": "Hindi", "default_language": "English", "language_keywords": [["Telugu", "telugu|gemini|\\bmaa\\b|star ?maa|\\betv\\b|tollywood|cinemalu|svbc|janapadalu|saptagiri|yadagiri"], ["Tamil", "tamil|\\bsun (tv|music|news|life)|kollywood|vijay|polimer|kalaignar|thanthi|podhigai"], ["Malayalam", "malayalam|asianet|mazhavil|surya|\\bkerala|manorama|mathrubhumi"], ["Kannada", "kannada|udaya|suvarna|sandalwood|chandana"], ["Bengali", "bangla|bengali|kolkata"], ["Marathi", "marathi|maharashtra|sahyadri"], ["Gujarati", "gujarat|girnar|valam dayro"], ["Punjabi", "punjab|\\bptc\\b"], ["Odia", "odia|oriya|odisha"], ["Bhojpuri", "bhojpuri"], ["Nepali", "nepal"], ["Sinhala", "sinhala|sri lanka|sirasa|hiru|derana"], ["Urdu", "urdu"], ["Hindi", "hindi|\\bdd (national|news)|bollywood|aaj tak|\\bzee (tv|cinema|anmol)|sony (sab|max)|\\bb4u|aastha|sanskar|satsang|\\bshubh|ishwar|divya|sadhna|bhajan|bhakti|\\bdharm|adhyatm|atmadarshan|jyotish|kartavya|kalyan tv|kripa tv|sharnam|sanatan|shri shyam|sai leela|vedic tv|vedant|vidhata|subharti|sanmarg|shiksha tv|disha tv|anand tv|aadinath|hare krsna|haryana|hi dost|india tv yoga|astroscience|peace of mind|songdew|awakening tv|bless tv|total bhakti"], ["English", "english|\\bbbc|\\bcnn|bloomberg|al jazeera|\\bnhk|france 24|\\bdw\\b|euronews|sky news|\\bcbc"], ["Persian", "persian|persiana|farsi"]], "genre_keywords": [["News", "news|samachar|\\btv9\\b|\\bntv\\b|\\bv6\\b|sakshi|\\babn\\b|\\bhmtv|\\btv5\\b|10 ?tv|aaj tak"], ["Kids", "kids|cartoon|pogo|\\bnick|disney|chintu|chutti|kochu|hungama|sonic|\\bcn\\b"], ["Devotional", "bhakt|bhakti|devotion|aastha|sanskar|\\bsvbc|\\bgod\\b|darshan|keerthana|tirumala|shubh"], ["Movies", "movie|cinema|cinemalu|\\bfilms?\\b|multiplex|talkies"], ["Music", "music|musix|\\bbeats|songs|\\bhits\\b|\\b9xm|janapadalu|folk"], ["Sports", "sport|cricket|football|wwe"], ["Infotainment", "discovery|animal planet|nat ?geo|history|\\bfood|health|travel|docu"]], "overrides": {"Example Channel Name": {"language": "Telugu", "genre": "Music"}, "Gemini TV": {"language": "Telugu", "genre": "Entertainment"}, "Surya TV": {"language": "Malayalam", "genre": "Entertainment"}, "Sun Neo HD": {"language": "Hindi", "genre": "Entertainment"}}, "epg": {"urls": ["https://iptv-epg.org/files/epg-in.xml.gz", "https://epgshare01.online/epgshare01/epg_ripper_IN1.xml.gz"], "ids": {"TV9 Telugu": "TV9.Telugu.News.in", "SVBC Telugu": "SVBC.in", "ETV Music": "ETVAbhiruchi.in", "ETV Music US": "ETVAbhiruchi.in", "ABN Andhra Jyoti": "ABN.Andhra.Jyothi.in", "Swatantra TV": "Swatantra.News.in", "Bhakthi TV": "BhaktiTV.in", "Mahaa Bhakti": "Mahaa.Bhakthi.in", "Subhavaartha TV": "Subhavartha.TV.in", "ETV Andhra Pradesh": "ETVAndhraPradesh.in", "CVR English": "CVR.English.in", "Sankara TV": "SriSankaraTV.in", "India Daily 24×7": "IndiaDaily24x7.in", "Khabrain Abhi Tak": "KhabarainAbhiTak.in", "News State MP & CHG": "News.State.MPCG..in", "Zee Madhya Pradesh Chhattisgarh": "ZeeMadhyaPradeshChattisgarh.in", "Sarv Dharm Sangam": "Sarv.Dharam.Sangam.in", "Maha Movie": "Maha.Movies.in", "Shemaroo Filmi Gaane": "Shemaroo.Filmy.Gaane.in", "Dharm Sandesh": "DharmaSandesh.in", "Gyandarshan": "DDGyanDarshan.in", "Zee Cine Classic": "ZeeClassic.in", "News18 Punjab/Haryana/Himachal": "News18.Punjab.Haryana.in", "Boogle Bollywood": "Boogle.Bollywood.in"}}, "logos": {"_help": "use_site_posters: fall back to the site's portrait posters (gradient backgrounds) when no clean logo is found; urls: channel name -> logo url to force one", "use_site_posters": false, "urls": {"ETV Music": "https://jiotvimages.cdn.jio.com/dare_images/images/ETVMusic12.png", "ETV Music US": "https://jiotvimages.cdn.jio.com/dare_images/images/ETVMusic12.png"}}, "extra_sources": {"_help": "Extra stream sources merged in by organize-playlist.py. iptv-org: language code (as in https://iptv-org.github.io/iptv/languages/<code>.m3u) -> our language. Matching channels get extra backup streams; others are added.", "iptv-org": {"languages": {"tel": "Telugu", "tam": "Tamil", "hin": "Hindi", "kan": "Kannada", "mal": "Malayalam", "mar": "Marathi", "guj": "Gujarati", "pan": "Punjabi", "ori": "Odia", "bho": "Bhojpuri", "nep": "Nepali", "sin": "Sinhala"}}, "free-tv": {"groups": ["India"]}}, "renames": {"_help": "Channel name -> real name, for channels a source lists under another name (checked from the stream address). Applied to every source before grouping.", "Tollywood Plus": "Gemini TV", "Sun Gemini": "Gemini TV", "Mollywood Plus": "Surya TV", "Sun Surya HD": "Surya TV", "SVBC": "SVBC Telugu", "ETV Plus": "ETV Plus HD", "ETV Cinema": "ETV Cinema HD", "ETV AP": "ETV Andhra Pradesh", "CVR News English": "CVR English", "Murasu": "Kalaignar Murasu", "MN TV": "Marutam TV", "UTV HD": "Ultimate TV", "Victers Channel": "Kite Victers", "Navbharat": "Times Now Navbharat", "GNT": "Good News Today", "Boogle Bolly": "Boogle Bollywood", "Raj Music Malayalam": "Raj Musix Malayalam", "News Malayalam": "News Malayalam 24x7", "Mazhavil SD": "Mazhavil Manorama"}};
  // RULES-END
  const LANGS = RULES.languages, GENRES = RULES.genres, CAT_MAP = RULES.site_categories;
  const LANG_WORDS = RULES.language_keywords.map(([l, rx]) => [l, new RegExp(rx, 'i')]);
  const GENRE_WORDS = RULES.genre_keywords.map(([g, rx]) => [g, new RegExp(rx, 'i')]);
  const OVERRIDES = Object.fromEntries(Object.entries(RULES.overrides || {}).filter(([k]) => !k.startsWith('Example')));
  const find = (table, text) => (table.find(([, rx]) => rx.test(text)) || [null])[0];

  function realName(channel, label) {
    const geo = /geo ?lock/i.test(label);
    let l = (label || '').replace(/\s*[-–]?\s*(stream \d+|geo ?locked|multi audio|backup|link \d+)\s*$/i, '').replace(/^[\s-]+|[\s-]+$/g, '');
    const name = l && l.length > 2 && !/^stream \d+$/i.test(l) ? l : channel; // the stream's own label often names the real channel
    return { name: name.replace(/\s+/g, ' ').trim(), geo };
  }
  function classify(cats, text, name) {
    let lang = null, genre = null;
    for (const c of cats) {               // language categories win over genre categories
      const [l, g] = CAT_MAP[c] || [null, null];
      if (l && !lang) lang = l;
      if (g && (!genre || genre === 'Entertainment' || genre === 'Regional')) genre = g;
    }
    if (cats.includes('Doordarshan TV')) lang = lang || find(LANG_WORDS, text) || RULES.doordarshan_default_language;
    lang = lang || find(LANG_WORDS, text) || RULES.default_language || null;
    if (!genre || genre === 'Regional' || genre === 'Entertainment') genre = find(GENRE_WORDS, text) || genre || 'Entertainment';
    const o = OVERRIDES[name] || {};
    return { lang: o.language || lang, genre: o.genre || genre };
  }
  const isDirect = (u) => /\.(m3u8|mpd)(\?|$)/i.test(u) && !/play(er)?\.php/i.test(u);
  const q = (s) => String(s).replace(/"/g, "'");

  /* ================= UI ================= */
  const style = document.createElement('style');
  style.textContent = `
  #bmb-panel{position:fixed;top:16px;right:16px;z-index:2147483647;width:400px;max-height:92vh;display:flex;flex-direction:column;
    background:#16181d;color:#e8e8ea;font:13px/1.45 system-ui,sans-serif;border:1px solid #333;border-radius:10px;box-shadow:0 8px 30px #0009}
  #bmb-panel header{display:flex;justify-content:space-between;align-items:center;padding:9px 12px;border-bottom:1px solid #2a2d34;font-weight:600}
  #bmb-panel .body{padding:10px 12px;overflow:auto;flex:1}
  #bmb-panel h4{margin:10px 0 4px;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#8a90a0}
  #bmb-panel .cats{max-height:200px;overflow:auto;border:1px solid #2a2d34;border-radius:6px;padding:4px 6px;margin:6px 0;columns:2}
  #bmb-panel .cats label{display:block;padding:1px 0;cursor:pointer;break-inside:avoid;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #bmb-panel input[type=text],#bmb-panel select{box-sizing:border-box;padding:5px 7px;background:#0f1115;color:#eee;border:1px solid #333;border-radius:5px}
  #bmb-panel input[type=text]{width:100%}
  #bmb-panel button{background:#2f6fed;color:#fff;border:0;border-radius:5px;padding:6px 10px;cursor:pointer}
  #bmb-panel button.sec{background:#33363d}
  #bmb-panel button:disabled{opacity:.45;cursor:default}
  #bmb-panel .row{display:flex;gap:6px;align-items:center;margin:5px 0;flex-wrap:wrap}
  #bmb-panel .chip{background:#262a33;padding:3px 8px;border-radius:12px;font-size:12px}
  #bmb-panel progress{width:100%;height:8px}
  #bmb-panel .log{height:90px;overflow:auto;background:#0f1115;border-radius:5px;padding:6px;font:11px monospace;white-space:pre-wrap;color:#aab}
  #bmb-panel table{width:100%;border-collapse:collapse;font-size:12px}#bmb-panel td{padding:1px 4px;border-bottom:1px solid #22252c}
  #bmb-fab{position:fixed;bottom:18px;right:18px;z-index:2147483646;background:#2f6fed;color:#fff;border:0;border-radius:22px;padding:9px 14px;font:600 13px system-ui;cursor:pointer;box-shadow:0 4px 14px #0007;display:none}`;
  document.head.appendChild(style);

  const panel = document.createElement('div');
  panel.id = 'bmb-panel';
  panel.innerHTML = `
  <header>BhoomTV M3U Builder <span><button class="sec" id="bmb-min" title="Minimise">–</button></span></header>
  <div class="body">
    <h4>1 · Categories</h4>
    <input type="text" id="bmb-filter" placeholder="Filter… (e.g. telugu)">
    <div class="row" id="bmb-quick"></div>
    <div class="cats" id="bmb-cats">Loading…</div>
    <div class="row"><button class="sec" id="bmb-all">Select shown</button><button class="sec" id="bmb-none">Clear</button><span class="chip" id="bmb-count">0 selected</span></div>

    <h4>2 · Options</h4>
    <div class="row">Group by <select id="bmb-mode">
      <option value="org">Language (organized)</option><option value="site">Site category</option></select></div>
    <div class="row">Show first <select id="bmb-pref"><option value="">(default order)</option>${LANGS.map((l) => `<option>${l}</option>`).join('')}</select></div>
    <label class="row"><input type="checkbox" id="bmb-direct"> Only direct streams (.m3u8 / .mpd)</label>
    <label class="row"><input type="checkbox" id="bmb-first"> Only first stream per channel</label>
    <label class="row"><input type="checkbox" id="bmb-dedupe"> Remove duplicate URLs</label>
    <label class="row"><input type="checkbox" id="bmb-real"> Use real channel names (e.g. "Zee Telugu HD")</label>
    <div class="row">Parallel requests <select id="bmb-par"><option>1</option><option>2</option><option>3</option><option>4</option></select>
      &nbsp;Base delay ms <input type="text" id="bmb-delay" style="width:60px"></div>

    <h4>3 · Build</h4>
    <div class="row"><button id="bmb-go">Build playlist</button><button class="sec" id="bmb-stop" disabled>Stop</button>
      <button class="sec" id="bmb-dl" disabled>Download .m3u</button><button class="sec" id="bmb-copy" disabled>Copy</button></div>
    <progress id="bmb-prog" value="0" max="1"></progress>
    <div id="bmb-status">Idle</div>
    <div id="bmb-summary"></div>
    <div class="log" id="bmb-log"></div>
  </div>`;
  document.body.appendChild(panel);
  const fab = document.createElement('button');
  fab.id = 'bmb-fab'; fab.textContent = '📺 M3U Builder';
  document.body.appendChild(fab);

  const $ = (id) => document.getElementById(id);
  const log = (m) => { const l = $('bmb-log'); l.textContent += m + '\n'; l.scrollTop = l.scrollHeight; };
  const status = (m) => ($('bmb-status').textContent = m);
  const show = () => { panel.style.display = 'flex'; fab.style.display = 'none'; };
  $('bmb-min').onclick = () => { panel.style.display = 'none'; fab.style.display = 'block'; };
  fab.onclick = show;
  window.__bhoomBuilder = { show };

  // restore options
  const opts = { mode: 'org', pref: RULES.preferred_language, direct: true, first: false, dedupe: true, real: true, par: '2', delay: '300', ...saved.opts };
  $('bmb-mode').value = opts.mode; $('bmb-pref').value = opts.pref; $('bmb-direct').checked = opts.direct;
  $('bmb-first').checked = opts.first; $('bmb-dedupe').checked = opts.dedupe; $('bmb-real').checked = opts.real;
  $('bmb-par').value = opts.par; $('bmb-delay').value = opts.delay;
  const readOpts = () => ({
    mode: $('bmb-mode').value, pref: $('bmb-pref').value, direct: $('bmb-direct').checked, first: $('bmb-first').checked,
    dedupe: $('bmb-dedupe').checked, real: $('bmb-real').checked, par: $('bmb-par').value, delay: $('bmb-delay').value,
  });
  panel.querySelectorAll('select,input').forEach((el) => el.addEventListener('change', () => save({ opts: readOpts() })));

  /* ================= categories ================= */
  const checked = () => [...$('bmb-cats').querySelectorAll('input:checked')];
  const updateCount = () => { $('bmb-count').textContent = checked().length + ' selected'; save({ cats: checked().map((i) => i.value) }); };

  async function loadCategories() {
    const d = parse(await fetch('/').then((r) => r.text()));
    const map = new Map();
    d.querySelectorAll('a[href*="/channel/"]').forEach((a) => {
      const href = abs(a.getAttribute('href')).pathname;
      const name = a.textContent.trim().replace(/\s+/g, ' ') || href.split('/').filter(Boolean).pop();
      if (!map.has(href) || name.length > map.get(href).length) map.set(href, name);
    });
    const box = $('bmb-cats'); box.innerHTML = '';
    [...map].sort((a, b) => a[1].localeCompare(b[1])).forEach(([href, name]) => {
      const l = document.createElement('label'); l.title = href;
      l.innerHTML = `<input type="checkbox" value="${href}" data-name="${q(name)}"> ${name}`;
      l.querySelector('input').checked = (saved.cats || []).includes(href);
      box.appendChild(l);
    });
    box.addEventListener('change', updateCount);
    // quick picks: one chip per language that has categories
    const quick = $('bmb-quick');
    ['Telugu', 'Tamil', 'Hindi', 'Kannada', 'Malayalam', 'English'].forEach((lang) => {
      const b = document.createElement('button'); b.className = 'sec'; b.textContent = '+ ' + lang;
      b.onclick = () => { box.querySelectorAll('input').forEach((i) => { if (i.dataset.name.toLowerCase().includes(lang.toLowerCase())) i.checked = true; }); updateCount(); };
      quick.appendChild(b);
    });
    updateCount();
  }
  $('bmb-filter').oninput = () => {
    const f = $('bmb-filter').value.toLowerCase();
    $('bmb-cats').querySelectorAll('label').forEach((l) => (l.style.display = (l.textContent + l.title).toLowerCase().includes(f) ? '' : 'none'));
  };
  $('bmb-all').onclick = () => { $('bmb-cats').querySelectorAll('label').forEach((l) => { if (l.style.display !== 'none') l.querySelector('input').checked = true; }); updateCount(); };
  $('bmb-none').onclick = () => { $('bmb-cats').querySelectorAll('input').forEach((i) => (i.checked = false)); updateCount(); };

  /* ================= fetching (shared adaptive throttle) ================= */
  let stopFlag = false, delay = 300, nextSlot = 0;
  async function throttle() {
    const now = Date.now(); const wait = Math.max(0, nextSlot - now);
    nextSlot = Math.max(now, nextSlot) + delay;
    if (wait) await sleep(wait);
  }
  async function fetchText(url) {
    for (let k = 0; k < 7; k++) {
      if (stopFlag) throw new Error('stopped');
      await throttle();
      const r = await fetch(url);
      if (r.ok) { delay = Math.max(+$('bmb-delay').value || 0, delay * 0.97); return r.text(); } // recover slowly
      if (r.status !== 429 && r.status < 500) throw new Error(r.status + ' ' + abs(url).pathname);
      delay = Math.min(5000, delay * 1.6 + 200);                                                 // back off on 429/5xx
      await sleep(delay * (k + 1));
    }
    throw new Error('gave up ' + abs(url).pathname);
  }
  async function pool(items, n, fn) {
    let i = 0;
    await Promise.all(Array.from({ length: n }, async () => { while (i < items.length && !stopFlag) await fn(items[i++]); }));
  }

  async function categoryChannels(path) {
    const links = new Set(); const seen = new Set(); let url = path;
    while (url && !seen.has(url) && !stopFlag) {
      seen.add(url);
      let d;
      try { d = parse(await fetchText(url)); } catch (e) { log('  ! ' + e.message); break; }
      d.querySelectorAll('a[href*="/live/"]').forEach((a) => links.add(abs(a.getAttribute('href')).href));
      const next = d.querySelector('link[rel=next]')?.getAttribute('href') || d.querySelector('.pagination a.arrow_pag[href*="/page/"]')?.getAttribute('href');
      url = next ? abs(next).pathname : null;
    }
    return [...links];
  }

  const cache = new Map(); // page -> {name, logo, streams}; reused if you rebuild with other options
  async function channelInfo(page) {
    if (cache.has(page)) return cache.get(page);
    const d = parse(await fetchText(page));
    const name = ((d.querySelector('.sheader .data h1') || d.querySelector('h1'))?.textContent || page).trim();
    const logo = d.querySelector('.sheader .poster img')?.getAttribute('src') || '';
    const streams = [];
    for (const o of d.querySelectorAll('li[data-post]')) {
      if (stopFlag) break;
      try {
        const j = JSON.parse(await fetchText(`/wp-json/dooplayer/v2/${o.dataset.post}/${o.dataset.type}/${o.dataset.nume}`));
        let u = j.embed_url || '';
        const m = u.match(/[?&]source=([^&]+)/); if (m) u = decodeURIComponent(m[1]);
        if (/^https?:/.test(u)) streams.push({ label: (o.querySelector('.title')?.textContent || '').trim(), url: u });
      } catch (e) { if (!stopFlag) log('  ! ' + name + ': ' + e.message); }
    }
    const info = { name, logo, streams };
    if (!stopFlag) cache.set(page, info);
    return info;
  }

  /* ================= build ================= */
  let result = '';
  function render(pageCats, infos, o) {
    const rows = []; const seenUrl = new Set(); let dupes = 0;
    for (const [page, cats] of pageCats) {
      const ch = infos.get(page); if (!ch) continue;
      let ss = ch.streams.filter((s) => !o.direct || isDirect(s.url));
      if (o.first) ss = ss.slice(0, 1);
      for (const s of ss) {
        if (o.dedupe) { if (seenUrl.has(s.url)) { dupes++; continue; } seenUrl.add(s.url); }
        const rn = o.real ? realName(ch.name, s.label) : { name: ch.name, geo: /geo ?lock/i.test(s.label) };
        let group;
        if (o.mode === 'org') {
          const { lang, genre } = classify(cats, `${rn.name} ${ch.name}`, rn.name);
          group = lang || 'Other';   // one group per language (genre only orders channels inside it)
        } else group = cats.join(' · ');
        if (!isDirect(s.url)) group += ' (Web player)';
        rows.push({ group, name: rn.name, geo: rn.geo, logo: ch.logo, url: s.url, lang: group.replace(' (Web player)', ''), genre: o.mode === 'org' ? classify(cats, `${rn.name} ${ch.name}`, rn.name).genre : '' });
      }
    }
    if (o.mode === 'org') { // fold tiny language sub-groups (<3 channels) into "<Lang> | Entertainment"
      const size = {}; rows.forEach((r) => { (size[r.group] ||= new Set()).add(r.name); });
      rows.forEach((r) => { const [l, g] = r.group.split(' | '); if (g && !/^(News|Entertainment)/.test(g) && size[r.group].size < RULES.min_group_size) r.group = `${l} | Entertainment`; });
    }
    const langRank = (r) => { if (o.pref && r.lang === o.pref) return -1; const i = LANGS.indexOf(r.lang); return i < 0 ? 99 : i; };
    const genreRank = (r) => { const g = r.genre || ''; const i = GENRES.indexOf(g); return (i < 0 ? 50 : i) + (r.group.includes('(Web player)') ? 100 : 0); };
    rows.sort((a, b) => o.mode === 'org'
      ? langRank(a) - langRank(b) || genreRank(a) - genreRank(b) || a.group.localeCompare(b.group) || a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
      : a.group.localeCompare(b.group) || a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
    // number backup streams of the same channel within a group
    const tally = {}, idx = {};
    rows.forEach((r) => { const k = r.group + '\u0000' + r.name; tally[k] = (tally[k] || 0) + 1; });
    const lines = [];
    const groups = new Map();
    for (const r of rows) {
      const k = r.group + '\u0000' + r.name; idx[k] = (idx[k] || 0) + 1;
      const title = r.name + (tally[k] > 1 ? ` (${idx[k]})` : '') + (r.geo ? ' [Geo]' : '');
      lines.push(`#EXTINF:-1 tvg-name="${q(r.name)}" tvg-logo="${r.logo}" group-title="${q(r.group)}",${title}`, r.url);
      groups.set(r.group, (groups.get(r.group) || 0) + 1);
    }
    const channels = Object.keys(tally).length;
    const stamp = `# Built ${new Date().toISOString().slice(0, 10)} · ${channels} channels · ${rows.length} streams · ${groups.size} groups`;
    return { text: ['#EXTM3U', stamp, ...lines].join('\n') + '\n', streams: rows.length, groups, dupes };
  }

  $('bmb-go').onclick = async () => {
    const cats = checked().map((i) => ({ path: i.value, name: i.dataset.name }));
    if (!cats.length) return alert('Select at least one category.');
    const o = readOpts(); save({ opts: o });
    stopFlag = false; delay = Math.max(0, +o.delay || 0); nextSlot = 0;
    ['bmb-dl', 'bmb-copy', 'bmb-go'].forEach((id) => ($(id).disabled = true)); $('bmb-stop').disabled = false;
    $('bmb-log').textContent = ''; $('bmb-summary').innerHTML = '';
    const t0 = Date.now();
    const pageCats = new Map(); const infos = new Map();
    try {
      for (const c of cats) {
        if (stopFlag) break;
        status('Listing ' + c.name + '…');
        const links = await categoryChannels(c.path);
        links.forEach((l) => { if (!pageCats.has(l)) pageCats.set(l, []); pageCats.get(l).push(c.name); });
        log(`${c.name}: ${links.length} channels`);
      }
      const pages = [...pageCats.keys()]; let done = 0;
      $('bmb-prog').max = pages.length || 1;
      await pool(pages, +o.par || 1, async (page) => {
        try { const ch = await channelInfo(page); infos.set(page, ch); }
        catch (e) { if (!stopFlag) log('skip ' + abs(page).pathname + ' — ' + e.message); }
        done++; $('bmb-prog').value = done;
        const eta = done ? Math.round(((Date.now() - t0) / done) * (pages.length - done) / 1000) : 0;
        status(`Channel ${done}/${pages.length} · delay ${Math.round(delay)}ms · ~${Math.floor(eta / 60)}m${eta % 60}s left`);
      });
      const r = render(pageCats, infos, o);
      result = r.text;
      status(`${stopFlag ? 'Stopped (partial)' : 'Done'} — ${r.streams} streams, ${r.groups.size} groups` + (r.dupes ? `, ${r.dupes} duplicates removed` : '') + ` · ${Math.round((Date.now() - t0) / 1000)}s`);
      $('bmb-summary').innerHTML = '<table>' + [...r.groups].map(([g, n]) => `<tr><td>${g}</td><td style="text-align:right">${n}</td></tr>`).join('') + '</table>';
      $('bmb-dl').disabled = $('bmb-copy').disabled = r.streams === 0;
    } catch (e) { status('Error: ' + e.message); }
    $('bmb-go').disabled = false; $('bmb-stop').disabled = true;
  };
  $('bmb-stop').onclick = () => { stopFlag = true; status('Stopping…'); };
  $('bmb-dl').onclick = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([result], { type: 'audio/x-mpegurl' }));
    a.download = fileName();
    a.click();
  };
  // File names match the repo: all-channels-by-language.m3u, telugu-tv-and-news.m3u, telugu-tv-only.m3u ...
  function fileName() {
    const slug = (s) => s.toLowerCase().replace(/&/g, 'and').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    const all = $('bmb-cats').querySelectorAll('input').length;
    const sel = checked().map((i) => slug(i.dataset.name));
    const mode = $('bmb-mode').value;
    if (sel.length >= all - 1) return mode === 'org' ? 'all-channels-by-language.m3u' : 'all-channels-by-category.m3u';
    if (sel.length === 1) return `${sel[0]}-only.m3u`;
    const first = sel[0].split('-')[0];                       // "telugu-tv" + "telugu-news" -> "telugu-tv-and-news"
    if (sel.every((s) => s.startsWith(first + '-'))) return `${first}-${sel.map((s) => s.slice(first.length + 1)).join('-and-')}.m3u`;
    return sel.length <= 3 ? `${sel.join('-and-')}.m3u` : 'mixed-channels.m3u';
  }
  $('bmb-copy').onclick = async () => { await navigator.clipboard.writeText(result); status('Copied to clipboard'); };

  loadCategories().catch((e) => ($('bmb-cats').textContent = 'Failed to load categories: ' + e.message));
})();
