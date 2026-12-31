/* FirstCheck: read-only screens. The address after # is the screen, so the Back key of the phone works.
   #/  choice of sector | #/CH2 machines | #/CH2/fav | #/CH2/recent | #/SV39020/b/A16.5 (alarm by address) | #/SV39020/alarms | #/SV39020/io | #/SV39020/a/12/summary|ladder|position | #/SV39020/s/R328.7 | #/SV39020/c/14
   #/CH2/parts spare parts of the sector | #/SV39021/parts | #/SV39021/p/14 */
var BARROS = (function () {
  'use strict';
  var esc = LADDER.esc, el = function (id) { return document.getElementById(id); }, view = el('view');
  var machines = [], built = '', data = null, loading = null, zoom = null, search = {}, kind = {}, scroll = {}, shown = '', index = null, zoomed = '', parts = null, pick = {}, sectors = [], sector = '', indexes = {}, allParts = {}, manuals = {}, loadingManual = {}, proceduresList = null, loadingProcedures = false, procWaiters = [], guideCat = {}, up = '', started = false;
  var STEP = 80;

  function load(k) { try { var x = JSON.parse(localStorage.getItem(k)); return Array.isArray(x) ? x : []; } catch (e) { return []; } }
  function store(k, x) { try { localStorage.setItem(k, JSON.stringify(x)); } catch (e) { /* the list is only a shortcut */ } }
  function same(m, a) { return function (x) { return x.m === m && x.a === a; }; }
  function other(m, a) { return function (x) { return x.m !== m || x.a !== a; }; }
  function star(on) { var s = el('star'); s.hidden = on === undefined; s.className = on ? 'on' : ''; s.setAttribute('aria-pressed', String(!!on)); }
  function app() { return window.BarrosApp || null; }
  function hasDrawing() { try { return !!(app() && data && app().hasDrawing(data.machine)); } catch (e) { return false; } }
  function hasManual(id) { try { return !!(app() && app().hasManual && app().hasManual(id)); } catch (e) { return false; } }
  function hasProcedurePdf(id) { try { return !!(app() && app().hasProcedurePdf && app().hasProcedurePdf(id)); } catch (e) { return false; } }
  function page(n) { return hasDrawing() ? '<a class="page" data-page="' + n + '">Drawing page ' + n + '</a>' : 'Drawing page ' + n; }
  function manualPage(id, n) { return hasManual(id) ? '<a class="page" data-manual="' + esc(id) + '" data-mpage="' + n + '">Manual ' + esc(id) + ' page ' + n + '</a>' : 'Manual ' + esc(id) + ' page ' + n; }
  function info(m) { return machines.filter(function (x) { return x.id === m; })[0] || { id: m, name: '', kind: '' }; }
  function own() { return machines.filter(function (m) { return m.sector === sector; }); }
  function inSector(name) { sector = name; index = indexes[name] || null; parts = allParts[name] || null; try { localStorage.setItem('sector', name); } catch (e) { /* only a shortcut */ } }
  function script(src, ok, bad) {
    if (window.BARROS_STORE) { BARROS_STORE.loadScript(src, ok, bad); return; }
    var s = document.createElement('script'); s.src = src; s.onload = function () { s.remove(); ok(); }; s.onerror = function () { s.remove(); bad(); }; document.body.appendChild(s);
  }
  function webMetaLine() {
    var m = window.BARROS_STORE && BARROS_STORE.meta();
    if (!m) return 'No offline package loaded yet.';
    var bits = [];
    if (m.machines) bits.push(m.machines + ' machines');
    if (m.drawings) bits.push(m.drawings + ' drawings');
    if (m.manuals) bits.push(m.manuals + ' manual PDFs');
    if (m.procedurePdfs) bits.push(m.procedurePdfs + ' guide PDFs');
    return (bits.length ? bits.join(' · ') : 'Loaded') + ' · ' + m.filename + (m.importedAt ? ' (' + m.importedAt + ')' : '');
  }
  var DATA_URL = 'https://scaniaazureservices-my.sharepoint.com/:f:/g/personal/daniel_x_barros_scania_com/IgDnHH1HBOwXRIsdpH0YnrpDAfOzxMMJ8I8MJBYqjgoRAfA?e=O43eLe';
  var DATA_STEPS = '<ol class="web-steps"><li>Download the data package (.zip) with your Scania account and save it in Files.</li><li>Come back here and load it.</li></ol>';
  var DATA_DOWNLOAD_BTN = '<a class="next link-btn" href="' + DATA_URL + '" target="_blank" rel="noopener">Download data package</a>';
  function setupScreen(errText) {
    header('FirstCheck', 'Offline Web App · No data on server', false); el('look').hidden = false; tabs(null); tools('');
    view.innerHTML = '<div class="sum"><div class="web-box"><h3>Load your offline data package</h3>' +
      '<p>No factory backups, databases or PDFs are hosted online. Choose <b>firstcheck-web-data.zip</b> (alarms &amp; ladder) or <b>firstcheck-web-full.zip</b> (includes drawings &amp; manual PDFs) — it stays locally on this device for offline use.</p>' +
      DATA_STEPS +
      (errText ? '<p class="alert">' + esc(errText) + '</p>' : '') +
      DATA_DOWNLOAD_BTN +
      '<button class="next" id="loadZipBtn">Load Data Package (.zip)</button>' +
      '<div class="web-prog" id="zipProg" hidden><progress id="zipBar" max="100" value="0"></progress><p id="zipMsg"></p></div>' +
      '<p class="quiet">Tip: On iPhone Safari, tap Share &rarr; <b>Add to Home Screen</b> for full-screen offline use.</p>' +
      '</div><p class="quiet">Created by Daniel Barros · Read-only offline viewer</p></div>';
  }
  function triggerZipImport(file) {
    if (!file || !window.BARROS_STORE) return;
    var prog = el('zipProg'), bar = el('zipBar'), msg = el('zipMsg');
    if (!prog) { setupScreen(); prog = el('zipProg'); bar = el('zipBar'); msg = el('zipMsg'); }
    if (prog) prog.hidden = false;
    var btn = el('loadZipBtn'); if (btn) btn.disabled = true;
    BARROS_STORE.importZip(file, function (done, total, name) {
      if (bar) { bar.max = Math.max(1, total); bar.value = done; }
      if (msg) msg.textContent = 'Importing (' + done + ' / ' + total + '): ' + name;
    }).then(function () {
      machines = []; sectors = []; built = ''; data = null; index = null; parts = null;
      indexes = {}; allParts = {}; manuals = {}; loadingManual = {}; proceduresList = null; loadingProcedures = false; procWaiters = []; loading = null;
      script('data/machines.js', function () { location.replace('#/'); route(); }, function () { setupScreen('Imported ZIP did not contain a readable data/machines.js.'); });
    }).catch(function (err) {
      setupScreen((err && err.message) || 'Could not read the selected ZIP file.');
    });
  }
  var enc = encodeURIComponent;
  function dec(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }
  function go(h) { location.hash = h; }
  var ICON = {
    search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>', fav: '<svg viewBox="0 0 24 24"><path d="m12 3 3 6 6 1-4.500 4.500 1 6.500L12 18l-5.500 3 1-6.500L3 10l6-1z"/></svg>',
    recent: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/></svg>', parts: '<svg viewBox="0 0 24 24"><path d="M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10"/></svg>' };
  function header(title, sub, back) { el('title').textContent = title; el('sub').textContent = sub || ''; el('back').hidden = !back; up = ''; star(); el('look').hidden = title === 'Display & language'; menu(''); }
  function menu(on) {      // the four places of the sector; none = hidden
    var base = '#/' + sector; el('menu').hidden = !on; document.body.className = on ? '' : 'wide';
    el('menu').innerHTML = !on ? '' : [['search', 'Alarms and machines', base], ['fav', 'Favorites', base + '/fav'], ['recent', 'Recent', base + '/recent'], ['parts', 'Spare parts', base + '/parts']].map(function (x) {
      return '<button data-tab="' + x[2] + '" aria-label="' + x[1] + '"' + (x[0] === on ? ' class="on" aria-current="page"' : '') + '>' + ICON[x[0]] + '<span>' + ({search:'Search',fav:'Favorites',recent:'Recent',parts:'Parts'})[x[0]] + '</span></button>'; }).join('');
  }
  function find(hint) { return '<label class="find">' + ICON.search + '<input type="search" id="q" autocomplete="off" aria-label="' + hint + '" placeholder="' + hint + '"></label>'; }
  function tabs(list) {
    var n = el('tabs'); n.hidden = !list; n.innerHTML = (list || []).map(function (t) { return '<button data-tab="' + esc(t[1]) + '"' + (t[2] ? ' class="on"' : '') + '>' + esc(t[0]) + '</button>'; }).join('');
  }
  function tools(html) { el('tools').hidden = !html; el('tools').innerHTML = html || ''; }
  function more(rows, draw, empty) {      // long lists are added while scrolling
    var n = 0, box = document.createElement('div'); view.appendChild(box);
    function add() { box.insertAdjacentHTML('beforeend', rows.slice(n, n + STEP).map(draw).join('')); n += STEP; }
    add(); if (!rows.length) box.innerHTML = '<p class="count">' + esc(empty) + '</p>';
    view.onscroll = function () { if (n < rows.length && view.scrollTop + view.clientHeight > view.scrollHeight - 600) add(); };
    return function (y) { while (n < rows.length && view.scrollHeight < y + view.clientHeight) add(); view.scrollTop = y; };
  }

  function found(text) {      // the same alarm of several machines is one row
    var words = text.split(/\s+/), groups = {}, list = [], count = 0, why = [], here = own();
    index.alarms.forEach(function (a) {
      if (!includesMachine(here[a[0]])) return;
      if (a[5] && a[1].toLowerCase() !== text && a[2].toLowerCase() !== text) return;      // no known link: only for its exact number
      if (!a.words) a.words = a.slice(1, 5).join(' ').toLowerCase();
      if (!words.every(function (w) { return a.words.indexOf(w) >= 0; })) return;
      var k = a[1] + '|' + a[3], g = groups[k]; count++;
      if (!g) { g = groups[k] = { n: a[1], a: a[2], t: a[3], on: [] }; list.push(g); }
      g.on.push(a);
    });
    function exact(g) { return g.n.toLowerCase() === text || g.a.toLowerCase() === text ? 0 : 1; }
    list.sort(function (x, y) { return exact(x) - exact(y) || (x.n < y.n ? -1 : x.n > y.n ? 1 : 0); });
    Object.keys(index.hidden).forEach(function (r) {
      var m = index.hidden[r][text] || index.hidden[r][text.toUpperCase()];
      if (m) m = m.filter(function(i){ return includesMachine(here[i]); });
      if (m && m.length) why.push(text + ' ' + r + ': ' + m.map(function (i) { return (here[i].name + ' ' + here[i].id).trim(); }).join(', '));
    });
    view.innerHTML = why.map(function (w) { return '<p class="alert">' + esc(w) + '</p>'; }).join('') + '<p class="count">' + count + ' alarms in the machines of ' + sector + '</p>';
    return more(list, function (g) {
      return '<div class="row"><small><b>' + esc(g.n || g.a) + '</b></small><div>' + esc(g.t) + '</div><div class="chips">' + g.on.map(function (a) { var m = here[a[0]]; return '<button data-go="#/' + m.id + '/b/' + enc(a[2]) + '">' + esc((m.name + ' ' + m.id).trim()) + '</button>'; }).join('') + '</div></div>';
    }, 'No alarm found.');
  }
  var filters = Object.create(null);
  function portal(m) { return m.kind === 'GSA' || /^portal/i.test(m.name); }
  function includesMachine(m) {
    var f = filters[sector];
    return !f || (f === 'portal' ? portal(m) : f === 'machine' ? !portal(m) : f === 'kind:' + m.kind);
  }
  function machineCard(m) {
    return '<button class="card machine" data-go="#/' + esc(m.id) + '/alarms"><span><b>' +
      esc(m.name || m.id) + '</b>' + esc([m.id, m.kind].filter(Boolean).join(' · ')) +
      '</span><span>' + m.alarms + ' alarms</span></button>';
  }
  function home(tab) {
    var key = sector + 'home' + (tab || '');
    header(tab === 'fav' ? 'Favorites' : tab === 'recent' ? 'Recent' : 'FirstCheck', sector + ' · Read-only, data of ' + built, sectors.length > 1);
    up = '#/'; menu(tab || 'search'); el('look').hidden = false;
    var kinds = Array.from(new Set(own().map(function(m){ return m.kind; }).filter(Boolean))).sort();
    var choices = [['', 'All'], ['machine', 'Machines'], ['portal', 'Portals']].concat(
      kinds.map(function(k){ return ['kind:' + k, k]; }));
    tabs(null);
    var paramBtn = sector === 'CH3'
      ? '<button data-go="#/siemens-parameters">Siemens 840D</button>'
      : '<button data-go="#/parameters">FANUC parameters</button>';
    tools(find(tab ? 'Search this list' : 'Alarm, machine, operation or bit') +
      '<div class="scope"><div class="sectors">' + sectors.map(function(x){
        return '<button class="'+(sector===x.id?'on':'')+'" data-go="#/'+x.id+(tab?'/'+tab:'')+'">'+esc(x.id)+'</button>';
      }).join('') + '</div>' + (tab ? '' : '<select id="scope" aria-label="Machine type or manufacturer">' +
        choices.map(function(pair){return '<option value="' + esc(pair[0]) + '"' +
          (filters[sector] === pair[0] ? ' selected' : '') + '>' + esc(pair[1]) + '</option>';}).join('') + '</select>') + '</div>' +
      '<div class="sectors paramSectors">' + paramBtn + '<button data-go="#/guides">Guides</button></div>');
    var q = el('q'), mine = sector; q.value = search[key] || '';
    if (!tab) el('scope').onchange = function(){ filters[mine] = this.value; fill(); view.scrollTop = 0; };
    function fill() {
      var t = q.value.trim().toLowerCase(); search[key] = q.value; view.onscroll = null; view.innerHTML = '';
      if (tab) { saved(tab,t); return function(y){view.scrollTop=y;}; }
      if (t && !index) { view.innerHTML = '<p class="count">Loading...</p>'; return function () { }; }
      if (t && index) {
        var restore = found(t);
        var matches = own().filter(includesMachine).filter(function(x){return t.split(/\s+/).every(function(w){return [x.name,x.id,x.kind].join(' ').toLowerCase().includes(w);});});
        if (matches.length) {
          view.insertAdjacentHTML('afterbegin','<div class="grid">'+matches.map(machineCard).join('')+'</div>');
          if (!view.querySelector('.row')) view.querySelectorAll('.count').forEach(function(n){n.remove();});
        }
        return restore;
      }
      machineList();
      return function (y) { view.scrollTop = y; };
    }
    fill()(scroll[location.hash] || 0); q.oninput = function () { fill(); view.scrollTop = 0; };
    if (!tab && !index) { var here = location.hash; script('data/index_' + mine + '.js', function () { if (sector === mine) index = indexes[mine]; if (location.hash === here && q.value.trim()) fill(); }, function () { view.innerHTML = '<p class="alert">The alarm index could not be read.</p>'; }); }
  }
  function saved(tab,t) {
    var list = load(tab).filter(function (x) { return info(x.m).sector === sector && (!t || t.split(/\s+/).every(function(w){return [x.n,x.a,x.m,x.t,info(x.m).name].join(' ').toLowerCase().includes(w);})); });
    view.innerHTML = list.map(function (x) { return '<button class="row" data-go="#/' + esc(x.m) + '/b/' + enc(x.a) + '"><small><b>' + esc(x.n || x.a) + '</b><span>' + esc((info(x.m).name + ' ' + x.m).trim()) + '</span></small><div>' + esc(x.t) + '</div></button>'; }).join('') ||
      '<p class="count">' + (t ? 'No matches in this list.' : tab === 'fav' ? 'No favorites yet. Open an alarm and tap the star.' : 'No alarms opened yet.') + '</p>';
  }
  function machineList() {
    function group(name, list) {
      return '<h2>' + name + ' · ' + list.length + '</h2><div class="grid">' + list.map(machineCard).join('') + '</div>';
    }
    var list = own().filter(includesMachine);
    if (!list.length) { view.innerHTML = '<p class="count">No machines match this filter.</p>'; return; }
    view.innerHTML = [['Portals (GSA)', /^GSA$/], ['Machines (MAG)', /^MAG$/], ['Machines and portals (GROB)', /^GROB$/], [sector === 'CH2' ? 'Siemens machines' : 'Other machines', /^(?!(GSA|MAG|GROB)$)/]].map(function (g) {
      var found = list.filter(function (m) { return g[1].test(m.kind); }); return found.length ? group(g[0], found) : '';
    }).join('');
  }
  function sectorList() {
    if (!machines.length && window.BARROS_STORE) { setupScreen(); return; }
    header('FirstCheck', 'Choose the sector', false); el('look').hidden = false; tabs(null); tools('');
    view.innerHTML = '<div class="grid one">' + sectors.map(function (s) { return '<button class="card" data-go="#/' + s.id + '"><b>' + esc(s.id) + '</b><span>' + esc(s.title) + '<br>' + machines.filter(function (m) { return m.sector === s.id; }).length + ' machines</span></button>'; }).join('') + '</div>' +
      (window.BARROS_STORE ? '<div class="sum"><div class="web-box"><h3>Offline data on this device</h3><p class="quiet">' + esc(webMetaLine()) + '</p>' + DATA_STEPS + DATA_DOWNLOAD_BTN + '<button class="next" id="loadZipBtn">Load / Update Data (.zip)</button><div class="web-prog" id="zipProg" hidden><progress id="zipBar" max="100" value="0"></progress><p id="zipMsg"></p></div></div></div>' : '') +
      '<p class="count">Created by Daniel Barros</p>';
  }

  function ensureProcedures(done) {
    if (proceduresList !== null) { if (done) done(); return; }
    if (done) procWaiters.push(done);
    if (loadingProcedures) return;
    loadingProcedures = true;
    function finish() {
      loadingProcedures = false;
      var q = procWaiters.slice(); procWaiters = [];
      q.forEach(function (fn) { try { fn(); } catch (e) {} });
    }
    script('data/procedures.js', function () {
      if (proceduresList === null) proceduresList = [];
      finish();
    }, function () {
      proceduresList = [];
      finish();
    });
  }
  function procApplies(p, mObj) {
    var ap = (p && p.applies) || {};
    var sec = String(mObj.sector || '').toUpperCase();
    var mid = String(mObj.id || '').toUpperCase();
    var mk = String(mObj.kind || '').toUpperCase();
    var mc = String(mObj.controller || '').toLowerCase();
    if (ap.sectors && ap.sectors.length && sec && ap.sectors.map(function (s) { return s.toUpperCase(); }).indexOf(sec) < 0) return false;
    if (ap.machines && ap.machines.length) return !!(mid && ap.machines.map(function (x) { return x.toUpperCase(); }).indexOf(mid) >= 0);
    if (ap.kinds && ap.kinds.length) {
      if (ap.kinds.map(function (x) { return x.toUpperCase(); }).indexOf(mk) < 0) return false;
      if (ap.controllers && ap.controllers.length && mc && ap.controllers.map(function (x) { return x.toLowerCase(); }).indexOf(mc) < 0) return false;
      return true;
    }
    if (ap.controllers && ap.controllers.length) return !!(mc && ap.controllers.map(function (x) { return x.toLowerCase(); }).indexOf(mc) >= 0);
    return !!(ap.sectors && ap.sectors.length && sec);
  }
  function guidesForMachine(m) {
    if (!proceduresList || !proceduresList.length) return [];
    var x = info(m);
    var ctrl = (data && data.machine === m && data.controller) || x.controller || '';
    var mObj = { id: m, kind: x.kind || '', sector: x.sector || sector || '', controller: ctrl };
    return proceduresList.filter(function (p) { return procApplies(p, mObj); });
  }
  function guidesForSector(sec) {
    if (!proceduresList || !proceduresList.length) return [];
    var sUp = String(sec || '').toUpperCase();
    if (!sUp) return proceduresList.slice();
    return proceduresList.filter(function (p) {
      var secs = (p.applies && p.applies.sectors) || [];
      return secs.some(function (s) { return s.toUpperCase() === sUp; });
    });
  }
  function guideMatchesAlarm(p, code, text) {
    var mt = (p && p.match) || {};
    var cUp = String(code || '').trim().toUpperCase();
    if (cUp) {
      if (mt.codes && mt.codes.some(function (c) { return String(c).trim().toUpperCase() === cUp; })) return true;
      if (mt.code_regex) {
        try { if (new RegExp(mt.code_regex, 'i').test(cUp)) return true; } catch (e) {}
      }
    }
    var blob = (String(code || '') + ' ' + String(text || '')).toLowerCase();
    if (blob.trim() && mt.keywords && mt.keywords.some(function (k) { return blob.indexOf(String(k).toLowerCase()) >= 0; })) return true;
    return false;
  }
  function guidesForAlarm(m, code, text) {
    return guidesForMachine(m).filter(function (p) { return guideMatchesAlarm(p, code, text); });
  }
  function machineTabs(m, active) {
    var list = [['Alarms', '#/' + m + '/alarms', active === 'alarms'], ['I/O', '#/' + m + '/io', active === 'io'], ['Parts', '#/' + m + '/parts', active === 'parts']];
    if (active === 'guides' || guidesForMachine(m).length > 0) list.push(['Guides', '#/' + m + '/guides', active === 'guides']);
    return list;
  }
  function relatedGuidesHtml(m, code, text) {
    var list = guidesForAlarm(m, code, text);
    if (!list.length) return '';
    return '<h3>Related procedures</h3>' + list.map(function (p) {
      var to = '#/' + m + '/g/' + enc(p.id);
      return '<button class="guideLink" data-go="' + to + '"><span><b>' + esc(p.title) + (hasProcedurePdf(p.id) ? '<span class="pdfTag">PDF</span>' : '') + '</b><small>' + esc(p.category) + ' · ' + esc(p.summary) + '</small></span></button>';
    }).join('');
  }
  function guidesScreen(m) {
    var x = m ? info(m) : null, key = (m || sector || 'all') + 'guides';
    header(m ? (x.name ? x.name + '  ' : '') + m : 'Procedures & Guides', m ? 'Shop-floor procedures for this machine' : (sector ? sector + ' · ' : '') + 'Shop-floor procedures', true);
    if (!m) up = '#/' + sector;
    tabs(m ? machineTabs(m, 'guides') : null); menu(m ? ' ' : 'search'); tools('');
    if (proceduresList === null) {
      var here = location.hash;
      view.innerHTML = '<p class="count">Loading procedures...</p>';
      ensureProcedures(function () { if (location.hash === here) guidesScreen(m); });
      return;
    }
    var baseList = m ? guidesForMachine(m) : guidesForSector(sector);
    if (!baseList.length) {
      view.innerHTML = '<div class="info">No shop-floor procedures are mapped to this ' + (m ? 'machine' : 'sector') + '.</div>';
      return;
    }
    var cats = ['All'].concat(Array.from(new Set(baseList.map(function (p) { return p.category; }).filter(Boolean))));
    var activeCat = guideCat[key] || 'All';
    if (cats.indexOf(activeCat) < 0) activeCat = 'All';
    tools(find('Search guides, parameters or alarms') + (cats.length > 2 ? '<div class="chips">' + cats.map(function (c) {
      return '<button data-gcat="' + esc(c) + '"' + (activeCat === c ? ' class="on"' : '') + '>' + esc(c) + '</button>';
    }).join('') + '</div>' : ''));
    var q = el('q'); q.value = search[key] || '';
    function fill() {
      search[key] = q.value;
      var t = q.value.trim().toLowerCase(), cat = guideCat[key] || 'All';
      var words = t ? t.split(/\s+/) : [];
      var rows = baseList.filter(function (p) {
        if (cat !== 'All' && p.category !== cat) return false;
        if (!words.length) return true;
        var hay = [p.title, p.category, p.summary, p.when, (p.applies && p.applies.label) || '', (p.steps || []).join(' '), ((p.match && p.match.codes) || []).join(' ')].join(' ').toLowerCase();
        return words.every(function (w) { return hay.indexOf(w) >= 0; });
      });
      view.innerHTML = '<p class="count">' + rows.length + ' of ' + baseList.length + ' procedures</p>' +
        (rows.length ? rows.map(function (p) {
          var to = m ? '#/' + m + '/g/' + enc(p.id) : '#/guide/' + enc(p.id);
          return '<button class="row" data-go="' + to + '"><small><b>' + esc(p.category) + '</b><span>' +
            esc((p.applies && p.applies.label) || '') + (hasProcedurePdf(p.id) ? ' · PDF' : '') + '</span></small><div>' +
            esc(p.title) + '</div><em>' + esc(p.summary) + '</em></button>';
        }).join('') : '<p class="count">No procedure matches this search.</p>');
    }
    fill();
    q.oninput = fill;
    el('tools').onclick = function (e) {
      var c = e.target.getAttribute('data-gcat'); if (!c) return;
      guideCat[key] = c;
      Array.prototype.forEach.call(el('tools').querySelectorAll('[data-gcat]'), function (b) { b.className = b === e.target ? 'on' : ''; });
      fill();
    };
  }
  function guideDetailScreen(m, id) {
    if (proceduresList === null) {
      header('Procedure', 'Loading...', true); tabs(null); tools(''); view.innerHTML = '<p class="count">Loading...</p>';
      var here = location.hash;
      ensureProcedures(function () { if (location.hash === here) guideDetailScreen(m, id); });
      return;
    }
    var p = proceduresList.filter(function (x) { return x.id === id; })[0];
    if (!p) { go(m ? '#/' + m + '/guides' : '#/guides'); return; }
    var x = m ? info(m) : null;
    header(p.category || 'Procedure', m ? (x.name ? x.name + '  ' : '') + m : (p.applies && p.applies.label) || '', true);
    tabs(null); tools(''); menu(m ? ' ' : 'search');
    var pdfBtn = hasProcedurePdf(p.id)
      ? '<button class="next" data-procpdf="' + esc(p.id) + '" data-proctitle="' + esc(p.title) + '">Open diagram PDF</button>'
      : (p.pdf && window.BARROS_STORE ? '<p class="quiet">Diagram PDF is included in firstcheck-web-full.zip.</p>' : '');
    view.innerHTML = '<div class="sum">' +
      (m ? '<div class="trail"><button data-go="#/' + esc(sector) + '">' + esc(sector) + '</button> / <button data-go="#/' + esc(m) + '/guides">' + esc(x.name || m) + ' Guides</button></div>' : '') +
      '<p class="say">' + esc(p.title) + '</p>' +
      '<div class="miniMeta">' + esc((p.applies && p.applies.label) || p.category) + ' · Offline</div>' +
      (p.when ? '<h3>When to use</h3><p>' + esc(p.when) + '</p>' : '') +
      (p.safety && p.safety.length ? '<div class="alert"><b>Safety &amp; cautions</b><ul style="margin:6px 0 0;padding-left:18px">' + p.safety.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('') + '</ul></div>' : '') +
      (p.prerequisites && p.prerequisites.length ? '<h3>Prerequisites &amp; tools</h3><div class="guideBox"><ul>' + p.prerequisites.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('') + '</ul></div>' : '') +
      '<h3>Step-by-step procedure</h3><ol class="guideSteps">' + (p.steps || []).map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('') + '</ol>' +
      (p.verification && p.verification.length ? '<h3>Verification</h3><div class="guideBox"><ul>' + p.verification.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('') + '</ul></div>' : '') +
      pdfBtn +
      (p.source ? '<p class="quiet">Source: ' + esc(p.source) + '</p>' : '') +
      '</div>';
  }

  function alarmRow(a) { return '<button class="row" data-go="#/' + data.machine + '/a/' + data.alarms.indexOf(a) + '/summary"><small><b>' + esc(a.n || a.a) + '</b><span>' + esc(a.a) + '</span></small><div>' + (a.w ? '&#9998; ' : '') + esc(a.m) + '</div></button>'; }
  function listScreen(m, what) {
    var x = info(m), io = what === 'io', key = m + what, here = location.hash; header((x.name ? x.name + '  ' : '') + m, io ? 'Inputs and outputs from the drawing' : 'Alarms of this machine', true); menu(' ');
    tabs(machineTabs(m, io ? 'io' : 'alarms'));
    ensureProcedures(function () { if (location.hash === here) tabs(machineTabs(m, io ? 'io' : 'alarms')); });
    tools(find(io ? 'Address, device or text' : 'Number, text or address') + (io ? '<div class="chips">' + ['All', 'Inputs', 'Outputs'].map(function (k) { return '<button data-kind="' + k + '"' + ((kind[m] || 'All') === k ? ' class="on"' : '') + '>' + k + '</button>'; }).join('') + '</div>' : ''));
    var q = el('q'); q.value = search[key] || '';
    function fill() {
      search[key] = q.value; var t = q.value.trim().toLowerCase(), rows, back;
      view.innerHTML = '';
      if (io) {
        var k = kind[m] || 'All';
        rows = data.io.filter(function (r) {
          return (k === 'All' || k.charAt(0) === r[9]) && (!t || [r[0], r[1], r[2], r[3], r[4]].join(' ').toLowerCase().indexOf(t) >= 0);
        });
        view.innerHTML = '<p class="count">' + rows.length + ' of ' + data.io.length + ' channels</p>';
        back = more(rows, function (r) { return '<button class="row" data-go="#/' + m + '/c/' + data.io.indexOf(r) + '"><small><b>' + (r[9] === 'I' ? 'IN · ' : r[9] === 'O' ? 'OUT · ' : '') + esc(r[0]) + (r[1] && r[1] !== r[0] ? ' &rarr; ' + esc(r[1]) : '') + '</b><span>' + esc(r[2]) + '</span></small><div>' + esc(r[3] || '[no text in drawing]') + '</div></button>'; }, 'No channel found.');
      } else {
        rows = data.alarms.filter(function (a) { return a.h ? a.n.toLowerCase() === t || a.a.toLowerCase() === t : !t || [a.n, a.a, a.m, a.k].join(' ').toLowerCase().indexOf(t) >= 0; });
        var why = Object.keys(data.hidden).filter(function (n) { return n.toLowerCase() === t; })[0];
        var ctrl = data.controller || info(m).controller || '', mpack = ctrl ? manuals[ctrl] : null, mrows = [];
        if (ctrl && !mpack && !loadingManual[ctrl]) {
          loadingManual[ctrl] = true;
          var here = location.hash;
          script('data/manuals_' + ctrl + '.js', function () { delete loadingManual[ctrl]; if (location.hash === here && el('q') && el('q').value.trim()) fill(); }, function () { delete loadingManual[ctrl]; });
        }
        if (mpack && t.length >= 2) {
          var seen = {}; rows.forEach(function (a) { if (a.n) seen[a.n.toUpperCase()] = 1; });
          var exactM = [], otherM = [], tUp = t.toUpperCase(), tNum = tUp.replace(/^[A-Z]+0*/, '');
          mpack.alarms.forEach(function (e, idx) {
            var code = e[0].toUpperCase(); if (seen[code]) return;
            var cNum = code.replace(/^[A-Z]+0*/, '');
            if (code === tUp || (tNum && cNum === tNum && /^\d+$/.test(tNum))) exactM.push([idx, e]);
            else if (!rows.length && (code.indexOf(tUp) >= 0 || (e[2] + ' ' + e[3] + ' ' + e[4]).toLowerCase().indexOf(t) >= 0)) otherM.push([idx, e]);
          });
          mrows = exactM.concat(otherM).slice(0, 25);
        }
        view.innerHTML = (why ? '<p class="alert">' + esc(why + ': ' + data.hidden[why]) + '</p>' : '') + '<p class="count">' + rows.length + ' of ' + data.alarms.filter(function (a) { return !a.h; }).length + ' alarms' + (mrows.length ? ' + ' + mrows.length + ' from manual' : '') + '</p>';
        back = more(rows, alarmRow, mrows.length ? '' : 'No alarm found.');
        if (mrows.length) {
          view.insertAdjacentHTML('beforeend', '<h3>Manufacturer manual (' + esc(mpack.label || ctrl) + ')</h3>' + mrows.map(function (item) {
            var idx = item[0], e = item[1];
            return '<button class="row" data-go="#/' + m + '/m/' + idx + '"><small><b>' + esc(e[0]) + '</b><span>Manual · ' + esc(e[5]) + ' p.' + e[6] + '</span></small><div>' + esc(e[2] || '[see manual]') + '</div></button>';
          }).join(''));
        }
      }
      return back;
    }
    var restore = fill(); restore(scroll[location.hash] || 0);
    q.oninput = fill;
    el('tools').onclick = function (e) { var k = e.target.getAttribute('data-kind'); if (!k) return; kind[m] = k; Array.prototype.forEach.call(el('tools').querySelectorAll('[data-kind]'), function (b) { b.className = b === e.target ? 'on' : ''; }); fill(); };
  }

  function told(t) { return t ? t.map(function (i) { return data.lines[i]; }).join('\n') : ''; }      // every line is stored once
  function links(s) {
    return esc(s)
      .replace(/PDF page (\d+)/g, function (_, n) { return page(n); })
      .replace(/Manual \[([^\]]+)\] page (\d+)/g, function (_, id, n) { return manualPage(id, n); });
  }
  function part(s) {      // '+1CF1-1BE121.0: CODE | SUPPLIER | NAME'; the code opens the parts list
    var i = s.indexOf(': '), x = s.slice(i + 2).split(' | ');
    return '<div class="part"><a class="page" data-parts="' + data.machine + '" data-find="' + esc(x[0]) + '">' + esc(x[0]) + '</a> ' + esc(x.slice(1).join(', ')) + '<br><span class="f">' + esc(s.slice(0, i)) + '</span></div>';
  }
  function shelves(at, item, warning) {
    return '<div class="shelves">' + at.map(function(s){
      return '<button class="shelf" data-go="#/bin/'+[item,s[0],s[1],warning||''].map(function(v){return esc(enc(v));}).join('/')+'"><b>'+esc(s[0])+'</b><span>'+esc(s[1])+'</span><small>Enlarge ›</small></button>';
    }).join('')+'</div>';
  }
  function binScreen(p) {
    header('Stock location','Maximo · Södertälje',true);tabs(null);tools('');
    view.innerHTML='<div class="sum address"><h2>Maximo item</h2><strong>'+esc(p[1])+'</strong><h2>Storeroom</h2><strong>'+esc(p[2])+'</strong><h2>Bin</h2><b>'+esc(p[3])+'</b>'+(p[4]?'<p class="warn">'+esc(p[4])+'</p>':'')+'<p class="quiet">Reference only. Quantity in stock is not shown.</p><button class="next" id="copyLocation">Copy item and location</button><button class="next" id="goBack">Back</button></div>';
    el('goBack').onclick=function(){history.back();};
    el('copyLocation').onclick=function(){
      var text='Maximo '+p.slice(1,4).join(' · ')+(p[4]?' · '+p[4]:'');
      if(app()&&app().copyLocation){app().copyLocation(text);this.textContent='Copied';}
      else this.textContent=text;
    };
    view.scrollTop=0;
  }
  function maximo(s) {      // '3947514: 001F, HYLLA 21E 06 2 | 067F, PV01 54E (warning)'
    var x = /^(\S+): (.*?)(?: \((the drawing .*)\))?$/.exec(s), at = x[2].split(' | ').map(function (p) { var i = p.indexOf(', '); return [p.slice(0, i), p.slice(i + 2)]; }), none = x[2].indexOf(', ') < 0;
    return '<div>Maximo ' + esc(x[1]) + (none ? ', ' + esc(x[2]) : '') + '</div>' + (none ? '' : shelves(at,x[1],x[3])) + (x[3] ? '<div class="warn">' + esc(x[3].charAt(0).toUpperCase() + x[3].slice(1)) + '.</div>' : '');
  }
  function heading(l) { return (l.charAt(0) + l.slice(1).toLowerCase()).replace(/\b(hmi|plc|nc|fb)\b/g, function (x) { return x.toUpperCase(); }); }
  function told2(text) {      // {SWE: '...', ENG: '...'} of the line 'HMI text:'
    var line = /\nHMI text: ([A-Z0-9]{3}: .*)/.exec(text), out = {}, k, names = { '2ND': 'SWE', '3RD': 'GER' }; if (!line) return null;
    line[1].split(/(?:^| \| )([A-Z]{3}|2ND|3RD): /).slice(1).forEach(function (x, i) { if (i % 2) out[k] = x; else k = names[x] || x; });
    Object.keys(out).forEach(function (a) { if (Object.keys(out).some(function (b) { return out[a] !== out[b] && out[b].indexOf(out[a]) >= 0; })) delete out[a]; }); return out;      // a text with only the device tag is no translation
  }
  function summary(text) {
    if (told2(text)) text = text.replace(/\nHMI text: .*/, '');      // shown above, one language at a time
    var cut = text.indexOf('\nALARM DETAILS\n'); return cut < 0 ? body(text) : [body(text.slice(0, cut)), body('\n' + text.slice(cut + 15))];
  }
  function body(text) {
    text = text.replace(/\n {6}(Part|Maximo) (.*)/g, function (_, k, s) { return (k === 'Part' ? '\u0001' : '\u0002') + s; });      // the order code and its shelves stay in the box of the device
    return text.split('\n').slice(1).map(function (l) {
      var ps = l.split(/(?=[\u0001\u0002])/); if (/^[^\u0001\u0002]/.test(l)) l = ps.shift(); var c = /^  \[ \] ([^|]+)\|(.*)$/.exec(l);
      if (c) { var d = c[1].trim().split(/\s{2,}/); return '<div class="check"><b>' + esc(d[0]) + '</b>' + (d[1] ? '<span class="as">' + esc(d.slice(1).join(' ')) + '</span>' : '') + c[2].split('|').map(function (p) { return '<span class="f">' + links(p.trim()) + '</span>'; }).join('') + ps.map(function (p) { return (p.charAt(0) === '\u0001' ? part : maximo)(p.slice(1)); }).join('') + '</div>'; }
      if (!l.trim()) return '';
      if (/^(OFFLINE|Drawing: |Full trace contains|  Shelves from Maximo)/.test(l)) return /^Full trace/.test(l) ? '' : '<p class="quiet">' + links(l) + '</p>';
      if (/^(?![A-Z]{1,2}\d)[A-Z][A-Z \/\u2014-]{4,}($| \(|:)/.test(l)) return '<h3>' + esc(heading(l)) + '</h3>';
      return '<p' + (l.charAt(0) === ' ' ? ' class="in"' : '') + '>' + links(l.trim()).replace(/^([A-Z]{1,2}\d+\.\d)\b/, '<b>$1</b>') + '</p>';
    }).join('');
  }

  function ladder(ids, mark, nothing, where) {
    where = where ? '<div class="info where">' + esc(where) + '</div>' : '';
    if (!ids || !ids.length) return '<div class="info">' + nothing + '</div>';
    return where + ids.map(function (i) {
      var n = data.nets[i]; if (n.x) return '<div class="net"><h4>' + esc(n.t) + '</h4><p>Graphic unavailable: ' + esc(n.x) + '. See the summary.</p></div>';
      var d = LADDER.draw(n, data.signals, mark);
      return '<div class="net"><h4>' + esc(n.t) + '</h4><div class="scroll" data-w="' + d.w + '" data-h="' + d.h + '">' + d.svg + '</div><p>Red = selected signal. Tap a signal to see where it comes from. No live values.' + (n.s ? ' Simplified: only the selected output of this network is drawn, with its complete condition.' : '') + '</p></div>';
    }).join('') + ZOOM;
  }
  /* Pictures of the fixture with a circle around the sensors. channels: ['1X121.0', ...] */
  function picture(channels) {
    var x = data.pictures; if (!x || !channels) return '';
    var html = x.pages.map(function (p) {
      var on = channels.filter(function (c) { return p.sensors[c]; }), W = 1290, H = 1080; if (!on.length) return '';
      var imgSrc = window.BARROS_STORE ? BARROS_STORE.pictureUrl(p.file) : ('data/pictures/' + esc(p.file) + '.png');
      return '<h3>' + esc(p.title + ': ' + on.map(function (c) { return p.sensors[c][0]; }).join(', ')) + '</h3><div class="scroll" data-fit="1" data-w="' + W + '" data-h="' + H + '"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + H + '"><image href="' + imgSrc + '" width="' + W + '" height="' + H + '"/>' +
        on.map(function (c) { var s = p.sensors[c], at = ' cx="' + s[1] * W + '" cy="' + s[2] * H + '" r="30" fill="none"'; return '<circle' + at + ' stroke="#fff" stroke-width="14"/><circle' + at + ' stroke="#e87500" stroke-width="8"/>'; }).join('') + '</svg></div>';
    }).join('');
    if (!html) return '';
    return '<div class="fig">' + html + [x.note].concat(x.cautions.filter(function (c) { return c.sensors.some(function (s) { return channels.indexOf(s) >= 0; }); }).map(function (c) { return c.text; })).map(function (t) { return '<p>' + esc(t) + '</p>'; }).join('') + '</div>';
  }
  var ZOOM = '<div class="zoom"><button data-zoom="0.8">&minus;</button><button data-zoom="0">Fit</button><button data-zoom="1.25">+</button></div>';
  function fit(w, whole) { return whole ? Math.min(1, view.clientWidth / w) : Math.max(.9,Math.min(1.15, (view.clientWidth - 2) / w)); }
  function rescale() {
    Array.prototype.forEach.call(view.querySelectorAll('.scroll'), function (s) {
      var w = +s.getAttribute('data-w'), z = zoom || fit(w, s.hasAttribute('data-fit')), g = s.firstChild; g.setAttribute('width', w * z); g.setAttribute('height', s.getAttribute('data-h') * z); s.z = z;
    });
  }
  function setZoom(f) { var s = view.querySelector('.scroll'); if (!s) return; zoom = f ? Math.max(.3, Math.min(3, s.z * f)) : null; rescale(); }
  function pinch() {
    Array.prototype.forEach.call(view.querySelectorAll('.scroll'), function (s) {
      var start = 0, z0 = 1, x0 = 0, left = 0;
      function gap(t) { return Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY); }
      s.addEventListener('touchstart', function (e) { if (e.touches.length === 2) { start = gap(e.touches); z0 = s.z; x0 = (e.touches[0].clientX + e.touches[1].clientX) / 2; left = s.scrollLeft; } }, { passive: true });
      s.addEventListener('touchmove', function (e) { if (e.touches.length === 2 && start) { e.preventDefault(); zoom = Math.max(.3, Math.min(3, z0 * gap(e.touches) / start)); rescale(); s.scrollLeft = (left + x0) * zoom / z0 - x0; } }, { passive: false });
      s.addEventListener('touchend', function () { start = 0; });
    });
  }

  function alarmScreen(m, i, tab) {
    var a = data.alarms[i], base = '#/' + m + '/a/' + i + '/'; if (!a) return go('#/' + m + '/alarms');
    if (tab !== 'ladder' && (tab !== 'position' || !a.p)) tab = 'summary';
    if (tab === 'summary') { header('FirstCheck', '', true); menu('search'); } else header((a.n || a.a) + (tab === 'ladder' ? '  Ladder' : '  Sensor position'), a.m, true);
    var item = { m: m, a: a.a, n: a.n, t: a.m };
    star(load('fav').some(same(m, a.a))); store('recent', [item].concat(load('recent').filter(other(m, a.a))).slice(0, 30));
    el('star').onclick = function () { var f = load('fav'), had = f.some(same(m, a.a)); f = f.filter(other(m, a.a)); store('fav', had ? f : [item].concat(f)); star(!had); };
    zoom = tab === zoomed ? zoom : null; zoomed = tab;      // a picture and a ladder need different scales
    tabs(null); tools('');
    view.innerHTML = tab === 'ladder' ? ladder(a.l, a.z || [a.a], a.q ? 'Raised by an NC program: no PLC signal found for it. See Summary.' : 'No ladder: the program reads this bit, but no instruction turns it on (read or reset only).', a.y) : tab === 'position' ? picture(a.p) + ZOOM : alarmText(a, base, m);
    if (tab !== 'summary') {
      var tList = [['Summary',base+'summary',false],['Ladder',base+'ladder',tab==='ladder'],['I/O','#/'+m+'/io',false],['Parts','#/'+m+'/parts',false]];
      if (guidesForMachine(m).length > 0) tList.push(['Guides','#/'+m+'/guides',false]);
      tabs(tList);
      rescale(); pinch();
    } else {
      var num=view.querySelector('.gig'),lang=view.querySelector('.lang'), here = location.hash;
      num.insertAdjacentHTML('beforebegin','<div class="trail"><button data-go="#/'+sector+'">'+esc(sector)+'</button> / <button data-go="#/'+m+'/alarms">'+esc(info(m).name || m)+'</button> / '+esc(m)+'</div>');
      num.insertAdjacentHTML('afterbegin','<svg class="warningIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 2 21h20L12 3z M12 9v5m0 3v.2"/></svg>');
      if(lang){
        var pickLang=document.createElement('select');pickLang.setAttribute('aria-label','Alarm language');
        Array.prototype.forEach.call(lang.children,function(b){pickLang.add(new Option(b.textContent,b.textContent,false,b.classList.contains('on')));});
        pickLang.onchange=function(){lang.children[pickLang.selectedIndex].click();};
        lang.hidden=true;num.appendChild(pickLang);
      }
      var gTab = guidesForMachine(m).length > 0 ? '<button data-go="#/'+m+'/guides">Guides</button>' : '';
      el('say').insertAdjacentHTML('afterend','<div class="miniMeta">'+esc(info(m).kind)+' · '+esc(a.a)+' · Offline</div><div class="alarmTabs" id="alarmTabs"><button class="on" aria-current="page">Summary</button><button data-go="'+base+'ladder">Ladder</button><button data-go="#/'+m+'/io">I/O</button><button data-go="#/'+m+'/parts">Parts</button>'+gTab+'</div>');
      installChecks(m+'|'+i);
      if (proceduresList === null) {
        ensureProcedures(function () {
          if (location.hash !== here) return;
          var box = el('alarmGuides');
          if (box) box.innerHTML = relatedGuidesHtml(m, a.n || a.a, (a.m || '') + ' ' + (a.k || ''));
          var at = el('alarmTabs');
          if (at && guidesForMachine(m).length > 0 && !at.querySelector('[data-go$="/guides"]')) {
            at.insertAdjacentHTML('beforeend', '<button data-go="#/' + m + '/guides">Guides</button>');
          }
        });
      }
    }
  }
  // Session-only check marks toggled solely by the small .mark checkbox button.
  var reviewed = Object.create(null);
  function installChecks(key) {
    var cards = Array.prototype.slice.call(view.querySelectorAll('.check')).filter(function(c){return !c.closest('details');});
    if(!cards.length)return;
    var state=reviewed[key]||(reviewed[key]=new Set());
    function update(){
      cards.forEach(function(c,i){
        var active=state.has(i),btn=c.querySelector('.mark');
        btn.setAttribute('aria-pressed',String(active));btn.textContent=active?'✓':'';
        c.classList.toggle('reviewed',active);
      });
    }
    cards.forEach(function(c,i){
      c.classList.add('trackable');var b=document.createElement('button');b.type='button';b.className='mark';b.setAttribute('aria-label','Reviewed '+c.querySelector('b').textContent);
      b.onclick=function(e){e.stopPropagation();if(state.has(i))state.delete(i);else state.add(i);update();};
      c.insertBefore(b,c.firstChild);
    });
    update();
  }
  function alarmText(a, base, m) {
    var text = told(a.t), says = told2(text), s = summary(text), n = a.n || a.a, on = says && says[speech()] ? speech() : says ? Object.keys(says)[0] : '';
    var guidesHtml = m ? relatedGuidesHtml(m, n, (a.m || '') + ' ' + (a.k || '')) : '';
    return '<div class="sum"><h2 class="gig' + (n.length > 10 ? ' long' : '') + '" style="margin:0">' + esc(n) + '</h2><p class="say" id="say">' + esc(says ? says[on] : a.m) + '</p>' +
      (says && Object.keys(says).length > 1 ? '<div class="lang" role="group" aria-label="Language">' + Object.keys(says).map(function (k) { return '<button data-lang="' + k + '" data-say="' + esc(says[k]) + '"' + (k === on ? ' class="on"' : '') + '>' + k + '</button>'; }).join('') + '</div>' : '') +
      (typeof s === 'string' ? s : s[0]) + '<div id="alarmGuides">' + guidesHtml + '</div><div style="margin-top:24px"></div><button class="next" data-go="' + base + 'ladder">Ladder</button>' + (a.p ? '<button class="next" data-go="' + base + 'position">Sensor position</button>' : '') +
      (typeof s === 'string' ? '' : '<details><summary>PLC details</summary>' + s[1] + '</details>') + '</div>';
  }
  function speech() { try { return localStorage.getItem('language') || ''; } catch (e) { return ''; } }
  function manualAlarmScreen(m, idx) {
    var ctrl = data.controller || info(m).controller || '', mpack = ctrl ? manuals[ctrl] : null;
    if (!mpack) {
      header(m, 'Loading manual...', true); tabs(null); tools(''); view.innerHTML = '<p class="count">Loading...</p>';
      var here = location.hash;
      script('data/manuals_' + ctrl + '.js', function () { if (location.hash === here) manualAlarmScreen(m, idx); }, function () { view.innerHTML = '<p class="alert">Manual index could not be read.</p>'; });
      return;
    }
    var e = mpack.alarms[idx]; if (!e) return go('#/' + m + '/alarms');
    header(e[0], (info(m).name ? info(m).name + ' ' : '') + m, true); tabs(null); tools('');
    if (ctrl.indexOf('fanuc') === 0) tools('<button class="next" data-go="#/parameters/' + enc(e[0]) + '">Find related parameters</button>');
    else if (ctrl.indexOf('siemens') === 0) tools('<button class="next" data-go="#/siemens-parameters/' + enc(e[0]) + '">Find related parameters</button>');
    var mTitle = (mpack.manuals && mpack.manuals[e[5]]) || e[5];
    view.innerHTML = '<div class="sum"><h2 class="gig' + (e[0].length > 10 ? ' long' : '') + '" style="margin:0">' + esc(e[0]) + '</h2><p class="say">' + esc(e[2] || '') + '</p>' +
      '<p class="quiet">' + esc(mpack.label || ctrl) + (e[1] ? ' · ' + esc(e[1]) + ' alarm' : '') + ' · Not in machine PLC/PMC alarm list</p>' +
      (e[3] ? '<h3>Cause</h3><p>' + esc(e[3]) + '</p>' : '') +
      (Array.isArray(e[7]) && e[7].length ? '<h3>What to check (diagnostic context, read only)</h3>' +
        e[7].map(function (line) { return '<p>' + esc(line) + '</p>'; }).join('') : '') +
      (e[4] ? '<h3>' + esc(e[8] || 'Remedy') + '</h3><p>' + esc(e[4]) + '</p>' : '') +
      '<div id="alarmGuides">' + relatedGuidesHtml(m, e[0], (e[2] || '') + ' ' + (e[3] || '')) + '</div>' +
      '<h3>Source</h3><p>' + esc(mTitle) + (hasManual(e[5]) ? ' · page ' + e[6] : '<br>' + manualPage(e[5], e[6])) + '</p>' +
      (hasManual(e[5]) ? '<button class="next" data-manual="' + esc(e[5]) + '" data-mpage="' + e[6] + '">Open manual PDF (page ' + e[6] + ')</button>' : '') +
      '<p class="quiet">Offline manufacturer manual reference.</p></div>';
    if (proceduresList === null) {
      var hereM = location.hash;
      ensureProcedures(function () {
        if (location.hash !== hereM) return;
        var box = el('alarmGuides');
        if (box) box.innerHTML = relatedGuidesHtml(m, e[0], (e[2] || '') + ' ' + (e[3] || ''));
      });
    }
  }
  function signalScreen(m, a) {
    if (zoomed !== 'ladder') { zoom = null; zoomed = 'ladder'; }
    var s = data.signals[a] || {}, local = a.indexOf('VL') === 0;
    header((local ? '' : a + ' ') + (s.s || (local ? a : '')), s.c || [info(m).name, m].filter(Boolean).join('  |  '), true); tabs(null); tools('');
    var fallback = esc(told(s.i) || 'Not found in this program.')
      .replace("Click &#39;Open drawing&#39; to see this page.", '').replace("Click 'Open drawing' to see this page.", '')
      .replace("Click &#39;Open manual&#39; to see this page.", '').replace("Click 'Open manual' to see this page.", '')
      .replace(/PDF page (\d+)/g, function (_, n) { return page(n); })
      .replace(/Manual \[([^\]]+)\] page (\d+)/g, function (_, id, n) { return manualPage(id, n); });
    view.innerHTML = (s.p && s.l ? '<div class="info">' + page(s.p) + '</div>' : '') + ladder(s.l, [a], fallback, s.y === undefined ? '' : data.lines[s.y]);
    rescale(); pinch();
  }
  function channelScreen(m, i) {
    var r = data.io[i]; if (!r) return go('#/' + m + '/io');
    header(r[0] + ' ' + r[2], r[3], true); tabs(null); tools('');
    function line(k, v) { return v ? '<p><b>' + k + ':</b> ' + v + '</p>' : ''; }
    view.innerHTML = '<div class="sum">' + line('Text', esc(r[3])) + line('Device', esc(r[2])) + line('Ladder address', esc(r[1] || 'not found in this ladder')) + line('Symbol', esc(r[4])) + line('Sheet', esc(r[5])) + line('Drawing', r[6] ? page(r[6]) : '') + line('Note', esc(r[7])) +
      (r[1] && data.signals[r[1]] ? '<p><a class="page" data-go="#/' + m + '/s/' + enc(r[1]) + '">Show this signal in the ladder</a></p>' : '') + '<h3>Alarms that use this signal (' + r[8].length + ')</h3></div>' + r[8].map(function (n) { return alarmRow(data.alarms[n]); }).join('') + picture([r[0]]);
    zoom = null; rescale(); pinch();
  }

  /* Spare parts from the parts list of the electrical drawings. row: [tag, item, qty, sheet, page, place, list page]; item: [name, text, type, supplier, article, group] */
  function plain(s) { return s.toUpperCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/AE/g, 'A').replace(/OE/g, 'O').replace(/AA/g, 'A').toLowerCase().replace(/[^0-9a-z]/g, ''); }
  function withParts(then) {
    if (parts) return then();
    var here = location.hash, mine = sector; view.innerHTML = '<p class="count">Loading...</p>';
    script('data/parts_' + mine + '.js', function () { if (sector === mine) parts = allParts[mine]; if (location.hash === here) then(); }, function () { view.innerHTML = '<p class="alert">The parts list could not be read.</p>'; });
  }
  function wanted(list, text, f) {
    var words = text.split(/\s+/).filter(Boolean).map(function (w) { return [w, plain(w)]; });
    return list.filter(function (r) {
      var t = parts.items[r[1]];
      if (f.g && parts.groups[t[5]] !== f.g || f.p && r[5] !== f.p || f.s && !(t[6] && t[6][0][1].length)) return false;
      if (!words.length) return true;
      if (!t.low) { var all = t.slice(0, 5).concat((t[6] || []).map(function (x) { return x[0]; })); t.low = all.join(' | ').toLowerCase(); t.code = all.map(plain).join('|'); }
      if (!r.low) { r.low = r[0].toLowerCase(); r.code = plain(r[0]); }
      return words.every(function (w) { return r.low.indexOf(w[0]) >= 0 || t.low.indexOf(w[0]) >= 0 || w[1] && (r.code.indexOf(w[1]) >= 0 || t.code.indexOf(w[1]) >= 0); });
    });
  }
  function options(all, list, on) { return '<option value="">' + all + '</option>' + list.map(function (x) { return '<option value="' + esc(x[0]) + '"' + (x[0] === on ? ' selected' : '') + '>' + esc(x[1]) + '</option>'; }).join(''); }
  function partsScreen(m) {
    var x = m ? info(m) : null, key = (m || sector) + 'parts', f = pick[key] = pick[key] || { g: '', p: '' }, here = location.hash;
    header(m ? (x.name ? x.name + '  ' : '') + m : 'Spare parts', m ? 'Spare parts from the drawing' : 'All machines of ' + sector, true);
    tabs(m ? machineTabs(m, 'parts') : null); menu(m ? ' ' : 'parts'); tools('');
    if (m) ensureProcedures(function () { if (location.hash === here) tabs(machineTabs(m, 'parts')); });
    withParts(function () {
      var own = m ? parts.rows[m] : null, has = {}, where = {};
      if (m && !own) { view.innerHTML = '<div class="info">The electrical drawing of this machine has no parts list.</div>'; return; }
      Object.keys(parts.rows).forEach(function (id) { if (!m || id === m) parts.rows[id].forEach(function (r) { has[parts.items[r[1]][5]] = 1; if (r[5]) where[r[5]] = parts.places[r[5]]; }); });
      tools(find('Tag, code or Maximo item') + '<div class="picks"><select id="g" aria-label="Type of part">' + options('All types', parts.groups.filter(function (_, i) { return has[i]; }).map(function (g) { return [g, g]; }), f.g) + '</select>' +
        (m ? '<select id="p" aria-label="Place">' + options('All places', Object.keys(where).map(function (k) { return [k, where[k]]; }).sort(function (a, b) { return a[1] < b[1] ? -1 : 1; }), f.p) + '</select>' : '') + '</div><div class="chips"><button data-shelf="1"' + (f.s ? ' class="on"' : '') + '>Only with a shelf</button></div>');
      var q = el('q'); q.value = search[key] || '';
      function one(r) { var t = parts.items[r[1]]; return '<button class="row" data-go="#/' + m + '/p/' + own.indexOf(r) + '"><small><b>' + esc(r[0]) + '</b><span>Qty ' + r[2] + '</span></small><div>' + esc(t[2] || t[4]) + '</div><em>' + esc([t[0], t[3]].filter(Boolean).join(', ')) + '</em>' + place(t) + '</button>'; }
      function many(g) { var t = g.t; return '<div class="row"><small><b>' + esc(t[2] || t[4]) + '</b><span>' + esc(t[3]) + '</span></small><div>' + esc([t[0], t[1]].filter(Boolean).join(', ')) + '</div>' + place(t) + '<div class="chips">' + Object.keys(g.on).map(function (id) { return '<button data-parts="' + id + '">' + esc((info(id).name + ' ' + id).trim()) + ': ' + g.on[id] + '</button>'; }).join('') + '</div></div>'; }
      function fill() {
        var text = q.value.trim().toLowerCase(), rows; search[key] = q.value; view.innerHTML = ''; view.onscroll = null;
        if (m) { rows = wanted(own, text, f); view.innerHTML = '<p class="count">' + rows.length + ' of ' + own.length + ' parts</p>' + (parts.notes[m] ? '<p class="alert">' + esc(parts.notes[m]) + '</p>' : ''); return more(rows, one, 'No part found.'); }
        if (!text && !f.g && !f.s) { view.innerHTML = '<p class="count">Type a tag, an order code or a name to see which machines have the part.</p>'; return function () { }; }
        var groups = {}, list = [];
        Object.keys(parts.rows).forEach(function (id) { wanted(parts.rows[id], text, f).forEach(function (r) { var t = parts.items[r[1]], k = t[2] ? plain(t[2]) + '|' + plain(t[3]) : r[1], g = groups[k]; if (!g) { g = groups[k] = { t: parts.items[r[1]], on: {} }; list.push(g); } g.on[id] = (g.on[id] || 0) + r[2]; }); });
        view.innerHTML = '<p class="count">' + list.length + (list.length === 1 ? ' part' : ' different parts') + '. The number is the quantity found on each machine.</p>'; return more(list, many, 'No part found.');
      }
      fill()(scroll[location.hash] || 0); function again() { fill(); view.scrollTop = 0; } q.oninput = again;
      el('tools').onclick = function (e) { var b = e.target.closest('[data-shelf]'); if (!b) return; f.s = !f.s; b.className = f.s ? 'on' : ''; again(); };
      el('g').onchange = function () { f.g = this.value; again(); }; if (m) el('p').onchange = function () { f.p = this.value; again(); };
    });
  }
  function place(t) {      // the first shelf in the list; all of them on the page of the part
    if (!t[6]) return ''; var at = t[6][0][1], n = t[6].reduce(function (s, x) { return s + x[1].length; }, 0);
    return '<em class="at">Maximo ' + esc(t[6][0][0]) + (at.length ? ', ' + esc(at[0].join(' ')) + (n > 1 ? ' and ' + (n - 1) + ' more' : '') : '') + '</em>';
  }
  function stock(t) {
    if (!t[6]) return ''; return '<h3>Where the part is</h3>' + t[6].map(function (x) { return '<p>Maximo ' + esc(x[0]) + (x[1].length ? '' : ', no shelf in S\u00f6dert\u00e4lje') + '</p>' + (x[1].length ? shelves(x[1],x[0],t[7]?parts.check:"") : ''); }).join('') +
      (t[7] ? '<p class="warn">' + esc(parts.check) + '</p>' : '') + '<p class="quiet">Shelves from Maximo, ' + esc(parts.maximo) + '. Quantity in stock is not shown.</p>';
  }
  function partScreen(m, i) {
    header(m, 'Spare part', true); tabs(null); tools('');
    withParts(function () {
      var r = (parts.rows[m] || [])[i]; if (!r) return go('#/' + m + '/parts');
      var t = parts.items[r[1]], on = {}, k = plain(t[2]) + '|' + plain(t[3]); header(r[0], (info(m).name + ' ' + m).trim(), true); menu(' ');
      Object.keys(parts.rows).forEach(function (id) { parts.rows[id].forEach(function (y) { var z = parts.items[y[1]]; if (t[2] ? z[2] && plain(z[2]) + '|' + plain(z[3]) === k : !z[2] && z[4] === t[4] && z[0] === t[0]) on[id] = (on[id] || 0) + y[2]; }); });
      function line(n, v) { return v ? '<p><b>' + n + ':</b> ' + v + '</p>' : ''; }
      view.innerHTML = '<div class="sum"><h2 class="gig' + ((t[2] || t[4]).length > 10 ? ' long' : '') + '" style="margin:0">' + esc(t[2] || t[4]) + '</h2><p class="say">' + esc([t[0], t[3]].filter(Boolean).join(', ')) + '</p>' + stock(t) + '<h3>From the drawing</h3>' + line('Article no. (drawing)', esc(t[4])) + line('Description', esc(t[1])) + line('Quantity', r[2]) + line('Place', esc(parts.places[r[5]] || '')) + line('Type of part', esc(parts.groups[t[5]])) + line('Sheet', esc(r[3])) + line('Drawing', page(r[4])) + line('Parts list', page(r[6])) +
        '<h3>Machines with this part</h3><div><div class="chips" style="flex-wrap:wrap">' + Object.keys(on).map(function (id) { return '<button data-parts="' + id + '" data-find="' + esc(t[2] || t[4]) + '">' + esc((info(id).name + ' ' + id).trim()) + ': ' + on[id] + '</button>'; }).join('') + '</div></div></div>';
      view.scrollTop = scroll[shown] || 0;
    });
  }

  function lookScreen() {
    header('Display & language', 'FirstCheck 0.15 · Offline', true); tabs(null); tools('');
    view.innerHTML = '<div class="sum"><h3>Alarm language</h3><div class="chips">'+['ENG','SWE','GER'].map(function(k){return '<button data-prefer="'+k+'" class="'+(speech()===k?'on':'')+'">'+k+'</button>';}).join('')+'</div><p class="quiet">Uses the available alarm text when a translation is missing.</p><button class="next" id="sizeToggle">'+(document.documentElement.classList.contains('large')?'Standard text':'Larger text')+'</button><h3>Color</h3><div class="colors">' + LOOK.colors.map(function (c, i) { return '<button data-color="' + i + '" aria-label="' + c[1] + '"' + (i === LOOK.now.c ? ' class="on"' : '') + '><i style="background:' + c[0] + '"></i></button>'; }).join('') +
      '</div><h3>Screen</h3><div class="two">' + [['dark', 'Dark'], ['light', 'Light']].map(function (x) { return '<button data-mode="' + x[0] + '"' + (x[0] === LOOK.now.m ? ' class="on"' : '') + '>' + x[1] + '</button>'; }).join('') + '</div>' +
      (window.BARROS_STORE ? '<div class="web-box" style="margin-top:22px"><h3>Offline data (.zip)</h3><p class="quiet">' + esc(webMetaLine()) + '</p>' + DATA_STEPS + DATA_DOWNLOAD_BTN + '<button class="next" id="loadZipBtn">Load / Update Data (.zip)</button><div class="web-prog" id="zipProg" hidden><progress id="zipBar" max="100" value="0"></progress><p id="zipMsg"></p></div>' + (machines.length ? '<button class="btn-danger" id="clearDataBtn">Clear offline data from this device</button>' : '') + '</div>' : '') +
      '</div>';
  }

  el('sun').onclick = function(){LOOK.set(null,LOOK.now.m==='dark'?'light':'dark');if(location.hash==='#/look')lookScreen();};
  try {document.documentElement.classList.toggle('large',localStorage.getItem('large')==='1');} catch(e){}
  document.addEventListener('click',function(e){
    var t=e.target.closest('[data-prefer],#sizeToggle,#loadZipBtn,#clearDataBtn');if(!t)return;
    if(t.id==='loadZipBtn'){var pk=el('zipPicker');if(pk){pk.value='';pk.click();}return;}
    if(t.id==='clearDataBtn'){
      if(!confirm('Remove all loaded FirstCheck data and PDFs from this device?'))return;
      BARROS_STORE.clearData().then(function(){
        machines=[];sectors=[];built='';data=null;index=null;parts=null;indexes={};allParts={};manuals={};loadingManual={};proceduresList=null;loadingProcedures=false;procWaiters=[];loading=null;
        location.replace('#/');setupScreen();
      });
      return;
    }
    if(t.id==='sizeToggle'){
      var large=document.documentElement.classList.toggle('large');
      try{localStorage.setItem('large',large?'1':'0');}catch(x){}
    }else{try{localStorage.setItem('language',t.dataset.prefer);}catch(x){}}
    lookScreen();
  });
  var picker = el('zipPicker');
  if (picker) picker.onchange = function () { if (picker.files && picker.files[0]) triggerZipImport(picker.files[0]); };
  var parameters, siemensParameters;
  function parameterText(s) {
    return s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .replace(/\b(velocidade|velocity)\b/g, 'speed')
      .replace(/\b(maxim[ao]|max|limite|limitation|limit)\b/g, 'maximum')
      .replace(/\bcorrente\b/g, 'current').replace(/\breferencia\b/g, 'reference');
  }
  function parameterList(rows) {
    return rows.map(function (row) {
      return {row:row, title:parameterText(row.slice(1,3).join(' ')), text:parameterText(row.join(' '))};
    });
  }
  function parameterScreen(initial, isSiemens) {
    header(isSiemens ? 'Siemens 840D' : 'FANUC parameters', 'Read-only manual index', true);
    tabs(null); tools(''); up = '#/' + sector;
    var list = isSiemens ? siemensParameters : parameters;
    if (!list) {
      var here = location.hash;
      view.innerHTML = '<p class="count">Loading parameter index...</p>';
      script(isSiemens ? 'data/siemens_parameters.js' : 'data/parameters.js', function () {
        if (location.hash === here && (isSiemens ? siemensParameters : parameters)) parameterScreen(initial, isSiemens);
      }, function () { view.innerHTML = '<p class="alert">This package has no parameter index. Load an updated package.</p>'; });
      return;
    }
    var models = isSiemens ? ['840D MD/SD', 'S120 Drive'] : ['31i-A','31i-B','AC Servo','AC Spindle'];
    tools(find(isSiemens ? 'MD/SD, p/r, alarm or keyword' : 'Number, bit, alarm or keyword') +
      '<div class="scope"><select id="model" aria-label="Manual"><option value="">All manuals</option>' +
      models.map(function (m) { return '<option>'+m+'</option>'; }).join('') +
      '</select></div>');
    var q = el('q'), model = el('model'), limit = 30;
    q.value = initial || '';
    function render() {
      var terms = parameterText(q.value.trim()).split(/\s+/), results = [], top = [];
      list.forEach(function (item) {
        var r = item.row;
        if (model.value && r[0] !== model.value) return;
        if (!terms.every(function (t) { return item.text.includes(t); })) return;
        (terms.every(function (t) { return item.title.includes(t); }) ? top : results).push(r);
      });
      var exact = terms.join(' ');
      function priority(r) {
        var code = r[1].toLowerCase();
        if (code === exact || (/^\d+$/.test(exact) && ['md'+exact,'sd'+exact,'p'+exact,'r'+exact].indexOf(code) >= 0)) return 0;
        var title = parameterText(r[2]);
        if (terms.includes('maximum') && terms.includes('torque') && /torque maximum|maximum (motor )?torque/.test(title)) return 1;
        if (terms.includes('maximum') && terms.includes('speed') && /maximum (motor )?speed/.test(title)) return 1;
        return 2;
      }
      results = top.sort(function (a,b) { return priority(a)-priority(b); }).concat(results);
      view.innerHTML = '<p class="count">'+results.length+' references | Confirm model, axis and edition in the PDF before use.</p>' +
        results.slice(0,limit).map(function (r) {
          return '<details class="sum"><summary><b>'+esc(r[0])+' | '+esc(r[1])+'</b><p>'+esc(r[2])+'</p></summary>' +
            '<p>'+esc(r[3])+'</p>'+(r[6]?'<h3>Related alarms</h3><p>'+esc(r[6])+'</p>':'')+
            manualPage(r[4],r[5])+'</details>';
        }).join('') + (results.length>limit?'<button class="next" id="moreParams">Show more</button>':'');
      if (el('moreParams')) el('moreParams').onclick = function () { limit+=30; render(); };
    }
    q.oninput = model.onchange = function () { limit=30; view.scrollTop=0; render(); };
    render();
  }

  function route() {
    var p = location.hash.split('/').slice(1).map(dec), m = p[0], first = !started; view.onscroll = null; el('tools').onclick = null; started = true;
    if (m === 'bin') {shown=location.hash;binScreen(p);return;}
    if (m === 'parameters') { shown = location.hash; parameterScreen(p[1], false); return; }
    if (m === 'siemens-parameters') { shown = location.hash; parameterScreen(p[1], true); return; }
    if (m === 'guides') { shown = location.hash; guidesScreen(''); return; }
    if (m === 'guide') { shown = location.hash; guideDetailScreen('', p[1]); return; }
    if (m === 'look') { shown = location.hash; lookScreen(); return; }
    if (sectors.some(function (s) { return s.id === m; })) {
      shown = location.hash; if (m !== sector) inSector(m); if (p[1] === 'parts') partsScreen(''); else home(p[1] === 'fav' || p[1] === 'recent' ? p[1] : ''); return;
    }
    if (!m || !machines.some(function (x) { return x.id === m; })) {      // the app starts in the sector used last
      var last = ''; try { last = localStorage.getItem('sector') || ''; } catch (e) { /* choose again */ }
      if (sectors.length === 1) last = sectors[0].id; else if (!first) last = '';
      if (sectors.some(function (s) { return s.id === last; })) { location.replace('#/' + last); return; }
      shown = location.hash; view.innerHTML = ''; sectorList(); return;
    }
    if (info(m).sector !== sector) inSector(info(m).sector);
    if (!data || data.machine !== m) {
      header(m, 'Loading...', true); tabs(null); tools(''); view.innerHTML = ''; if (loading === m) return; loading = m;
      script('data/' + m + '.js', function () { loading = null; route(); }, function () { loading = null; view.innerHTML = '<p class="alert">The data of this machine could not be read.</p>'; });
      return;
    }
    if (p[1] === 'b') {
      var i = data.alarms.map(function (x) { return x.a; }).indexOf(p[2]);
      if (i >= 0) { location.replace('#/' + m + '/a/' + i + '/summary'); return; }
      shown = location.hash; header(p[2], [info(m).name, m].filter(Boolean).join('  |  '), true); tabs(null); tools(''); view.innerHTML = '<p class="alert">This alarm is not in the current data of this machine.</p>'; return;
    }
    shown = location.hash;
    if (p[1] === 'a') alarmScreen(m, +p[2], p[3]); else if (p[1] === 'm') manualAlarmScreen(m, +p[2]); else if (p[1] === 's') signalScreen(m, p[2]); else if (p[1] === 'c') channelScreen(m, +p[2]); else if (p[1] === 'guides') { guidesScreen(m); return; } else if (p[1] === 'g') { guideDetailScreen(m, p[2]); } else if (p[1] === 'parts') { partsScreen(m); return; } else if (p[1] === 'p') { partScreen(m, +p[2]); return; } else { listScreen(m, p[1] === 'io' ? 'io' : 'alarms'); return; }
    view.scrollTop = scroll[shown] || 0;
  }

  var tall = window.innerHeight;      // the menu leaves room while the keyboard is open
  window.addEventListener('resize', function () { tall = Math.max(tall, window.innerHeight); document.body.classList.toggle('typing', window.innerHeight < tall * .75 && document.activeElement && document.activeElement.id === 'q'); });
  view.addEventListener('scroll', function () { if (shown === location.hash) scroll[shown] = view.scrollTop; }, { passive: true });
  document.addEventListener('click', function (e) {
    var t = e.target.closest ? e.target.closest('[data-parts],[data-go],[data-tab],[data-page],[data-manual],[data-procpdf],[data-zoom],[data-a],[data-lang],[data-color],.two [data-mode]') : null; if (!t) return;
    if (t.hasAttribute('data-lang')) { try { localStorage.setItem('language', t.getAttribute('data-lang')); } catch (x) { /* until the next alarm */ } el('say').textContent = t.getAttribute('data-say'); Array.prototype.forEach.call(t.parentNode.children, function (b) { b.className = b === t ? 'on' : ''; }); return; }
    if (t.hasAttribute('data-color') || t.hasAttribute('data-mode')) { LOOK.set(t.hasAttribute('data-color') ? +t.getAttribute('data-color') : null, t.getAttribute('data-mode')); lookScreen(); return; }
    if (t.hasAttribute('data-parts')) { var id = t.getAttribute('data-parts'), to = '#/' + id + '/parts'; search[id + 'parts'] = t.getAttribute('data-find') || el('q').value; pick[id + 'parts'] = { g: t.hasAttribute('data-find') ? '' : pick[sector + 'parts'].g, p: '' }; scroll[to] = 0; go(to); }
    else if (t.hasAttribute('data-go')) { scroll[t.getAttribute('data-go')] = 0; go(t.getAttribute('data-go')); }
    else if (t.hasAttribute('data-tab')) {
      if (sectors.some(function (s) { return s.id === t.getAttribute('data-tab').split('/')[1]; }) && !/parts$/.test(t.getAttribute('data-tab'))) { search[sector + 'home' + (t.getAttribute('data-tab').split('/')[2] || '')] = ''; if (t.className) route(); }      // a search hides the lists of the start page
      location.replace(t.getAttribute('data-tab'));
    }      // tabs do not fill the Back history
    else if (t.hasAttribute('data-page')) app().openDrawing(data.machine, +t.getAttribute('data-page'));
    else if (t.hasAttribute('data-manual')) app().openManual(t.getAttribute('data-manual'), +t.getAttribute('data-mpage'));
    else if (t.hasAttribute('data-procpdf')) app().openProcedurePdf(t.getAttribute('data-procpdf'), t.getAttribute('data-proctitle') || '');
    else if (t.hasAttribute('data-zoom')) setZoom(+t.getAttribute('data-zoom'));
    else { var h = '#/' + data.machine + '/s/' + enc(t.getAttribute('data-a')); if (h !== location.hash) { scroll[h] = 0; go(h); } }
  });
  el('back').onclick = function () { if (up) go(up); else history.back(); };
  window.addEventListener('hashchange', route); window.addEventListener('resize', rescale);
  var api = {
    machines: function (x) { machines = x.list; sectors = x.sectors; built = x.built; route(); },
    data: function (x) { data = x; },
    parts: function (x) { allParts[x.sector] = x; },
    index: function (x) { indexes[x.sector] = x; },
    parameters: function (rows) { parameters = parameterList(rows); },
    siemensParameters: function (rows) { siemensParameters = parameterList(rows); },
    manuals: function (x) { manuals[x.controller] = x; },
    procedures: function (list) { proceduresList = Array.isArray(list) ? list : []; }
  };
  if (window.BARROS_STORE) {
    BARROS_STORE.init().then(function () {
      script('data/machines.js', function () {}, function () { setupScreen(); });
    });
  }
  return api;
})();
