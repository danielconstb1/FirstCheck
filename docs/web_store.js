/* FirstCheck Web / iPhone PWA offline storage and streaming ZIP loader.
   Reads firstcheck-web-data.zip or firstcheck-web-full.zip locally via File.slice() + DecompressionStream
   and persists all machine JS data, sensor PNGs, electrical drawings and manual PDFs in IndexedDB.
   Zero factory data is ever uploaded or stored on GitHub. */
var BARROS_STORE = (function () {
  'use strict';
  var DB_NAME = 'firstcheck_offline_v1', DB_VER = 1;
  var dbPromise = null;
  var drawingSet = new Set(), manualSet = new Set(), procedurePdfSet = new Set(), picUrls = Object.create(null), blobUrls = [];
  var metaInfo = null, ready = false;

  function openDb() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise(function (resolve, reject) {
      var req = indexedDB.open(DB_NAME, DB_VER);
      req.onupgradeneeded = function (e) {
        var db = e.target.result;
        if (!db.objectStoreNames.contains('files')) db.createObjectStore('files');
        if (!db.objectStoreNames.contains('pdfs')) db.createObjectStore('pdfs');
        if (!db.objectStoreNames.contains('meta')) db.createObjectStore('meta');
      };
      req.onsuccess = function () { resolve(req.result); };
      req.onerror = function () { reject(req.error || new Error('IndexedDB unavailable')); };
    });
    return dbPromise;
  }

  function idbGet(storeName, key) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(storeName, 'readonly');
        var req = tx.objectStore(storeName).get(key);
        req.onsuccess = function () { resolve(req.result); };
        req.onerror = function () { reject(req.error); };
      });
    });
  }

  function idbPut(storeName, key, val) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(storeName, 'readwrite');
        tx.objectStore(storeName).put(val, key);
        tx.oncomplete = function () { resolve(); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }

  function idbKeys(storeName) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(storeName, 'readonly');
        var req = tx.objectStore(storeName).getAllKeys();
        req.onsuccess = function () { resolve(req.result || []); };
        req.onerror = function () { reject(req.error); };
      });
    });
  }

  function idbClearAll() {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(['files', 'pdfs', 'meta'], 'readwrite');
        tx.objectStore('files').clear();
        tx.objectStore('pdfs').clear();
        tx.objectStore('meta').clear();
        tx.oncomplete = function () { resolve(); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }

  function revokeBlobs() {
    while (blobUrls.length) {
      try { URL.revokeObjectURL(blobUrls.pop()); } catch (e) {}
    }
    picUrls = Object.create(null);
  }

  function refreshIndex() {
    drawingSet.clear();
    manualSet.clear();
    procedurePdfSet.clear();
    revokeBlobs();
    return Promise.all([idbKeys('pdfs'), idbKeys('files'), idbGet('meta', 'info')]).then(function (res) {
      var pdfKeys = res[0], fileKeys = res[1];
      metaInfo = res[2] || null;
      pdfKeys.forEach(function (k) {
        if (k.indexOf('drawings/') === 0 && k.slice(-4) === '.pdf') drawingSet.add(k.slice(9, -4));
        else if (k.indexOf('manuals/') === 0 && k.slice(-4) === '.pdf') manualSet.add(k.slice(8, -4));
        else if (k.indexOf('procedures/') === 0 && k.slice(-4) === '.pdf') procedurePdfSet.add(k.slice(11, -4));
      });
      var picKeys = fileKeys.filter(function (k) { return k.indexOf('data/pictures/') === 0 && k.slice(-4) === '.png'; });
      return Promise.all(picKeys.map(function (k) {
        return idbGet('files', k).then(function (blob) {
          if (blob) {
            var u = URL.createObjectURL(blob);
            blobUrls.push(u);
            picUrls[k.slice(14, -4)] = u;
          }
        });
      }));
    }).then(function () {
      ready = true;
      return metaInfo;
    });
  }

  function init() {
    return refreshIndex().catch(function () { ready = true; return null; });
  }

  function loadScript(relPath, ok, bad) {
    var key = relPath.replace(/^\.?\//, '');
    idbGet('files', key).then(function (val) {
      if (typeof val !== 'string' || !val) { if (bad) bad(); return; }
      try {
        (new Function(val))();
        if (ok) ok();
      } catch (err) {
        if (bad) bad(err);
      }
    }).catch(function (err) { if (bad) bad(err); });
  }

  /* Streaming ZIP reader using File.slice() + DecompressionStream('deflate-raw').
     Supports STORE (0) and DEFLATE (8) plus ZIP64 central directory offsets. */
  function readU64(dv, off) {
    var lo = dv.getUint32(off, true), hi = dv.getUint32(off + 4, true);
    return hi * 4294967296 + lo;
  }

  function parseZipCentralDirectory(file) {
    var tailLen = Math.min(file.size, 65557);
    var tailStart = file.size - tailLen;
    return file.slice(tailStart, file.size).arrayBuffer().then(function (buf) {
      var dv = new DataView(buf);
      var eocd = -1;
      for (var i = buf.byteLength - 22; i >= 0; i--) {
        if (dv.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
      }
      if (eocd < 0) throw new Error('Not a valid ZIP archive (EOCD header not found).');
      var cdSize = dv.getUint32(eocd + 12, true);
      var cdOffset = dv.getUint32(eocd + 16, true);
      var total = dv.getUint16(eocd + 10, true);

      var need64 = (cdOffset === 0xffffffff || cdSize === 0xffffffff || total === 0xffff) && eocd >= 20 && dv.getUint32(eocd - 20, true) === 0x07064b50;
      var locatePromise = Promise.resolve({ cdOffset: cdOffset, cdSize: cdSize, total: total });
      if (need64) {
        var eocd64Off = readU64(dv, eocd - 12);
        locatePromise = file.slice(eocd64Off, eocd64Off + 56).arrayBuffer().then(function (b64) {
          var d64 = new DataView(b64);
          if (d64.getUint32(0, true) !== 0x06064b50) throw new Error('Invalid ZIP64 header.');
          return { total: readU64(d64, 32), cdSize: readU64(d64, 40), cdOffset: readU64(d64, 48) };
        });
      }
      return locatePromise.then(function (loc) {
        return file.slice(loc.cdOffset, loc.cdOffset + loc.cdSize).arrayBuffer().then(function (cdBuf) {
          var cd = new DataView(cdBuf);
          var dec = new TextDecoder('utf-8');
          var entries = [], pos = 0;
          while (pos + 46 <= cdBuf.byteLength) {
            if (cd.getUint32(pos, true) !== 0x02014b50) break;
            var method = cd.getUint16(pos + 10, true);
            var compSize = cd.getUint32(pos + 20, true);
            var uncompSize = cd.getUint32(pos + 24, true);
            var nameLen = cd.getUint16(pos + 28, true);
            var extraLen = cd.getUint16(pos + 30, true);
            var commLen = cd.getUint16(pos + 32, true);
            var localOff = cd.getUint32(pos + 42, true);
            var name = dec.decode(new Uint8Array(cdBuf, pos + 46, nameLen)).replace(/\\/g, '/').replace(/^\/+/, '');
            // Parse ZIP64 extra field (0x0001) when any 32-bit field is saturated
            if (compSize === 0xffffffff || uncompSize === 0xffffffff || localOff === 0xffffffff) {
              var ex = pos + 46 + nameLen, exEnd = ex + extraLen;
              while (ex + 4 <= exEnd) {
                var tag = cd.getUint16(ex, true), sz = cd.getUint16(ex + 2, true);
                if (tag === 0x0001) {
                  var ep = ex + 4;
                  if (uncompSize === 0xffffffff && ep + 8 <= ex + 4 + sz) { uncompSize = readU64(cd, ep); ep += 8; }
                  if (compSize === 0xffffffff && ep + 8 <= ex + 4 + sz) { compSize = readU64(cd, ep); ep += 8; }
                  if (localOff === 0xffffffff && ep + 8 <= ex + 4 + sz) { localOff = readU64(cd, ep); ep += 8; }
                  break;
                }
                ex += 4 + sz;
              }
            }
            pos += 46 + nameLen + extraLen + commLen;
            if (!name || name.slice(-1) === '/') continue;
            entries.push({ name: name, method: method, compSize: compSize, uncompSize: uncompSize, localOff: localOff });
          }
          return entries;
        });
      });
    });
  }

  function extractEntryBlob(file, entry, mime) {
    return file.slice(entry.localOff, entry.localOff + 30).arrayBuffer().then(function (lhBuf) {
      var lh = new DataView(lhBuf);
      if (lh.getUint32(0, true) !== 0x04034b50) throw new Error('Corrupt ZIP entry: ' + entry.name);
      var nameLen = lh.getUint16(26, true), extraLen = lh.getUint16(28, true);
      var dataStart = entry.localOff + 30 + nameLen + extraLen;
      var rawSlice = file.slice(dataStart, dataStart + entry.compSize);
      if (entry.method === 0) {
        return new Blob([rawSlice], { type: mime });
      }
      if (entry.method === 8) {
        if (typeof DecompressionStream === 'undefined') {
          throw new Error('Your browser does not support DecompressionStream (iOS 16.4+ Safari or modern browser required).');
        }
        var stream = rawSlice.stream().pipeThrough(new DecompressionStream('deflate-raw'));
        return new Response(stream).blob().then(function (b) { return new Blob([b], { type: mime }); });
      }
      throw new Error('Unsupported ZIP compression method ' + entry.method + ' for ' + entry.name);
    });
  }

  function importZip(file, onProgress) {
    var report = onProgress || function () {};
    return parseZipCentralDirectory(file).then(function (entries) {
      var wanted = entries.filter(function (e) {
        return e.name === 'manifest_data.json' || e.name.indexOf('data/') === 0 || e.name.indexOf('drawings/') === 0 || e.name.indexOf('manuals/') === 0 || e.name.indexOf('procedures/') === 0;
      });
      if (!wanted.some(function (e) { return e.name === 'data/machines.js'; })) {
        throw new Error('This ZIP does not look like a FirstCheck web data package (data/machines.js missing).');
      }
      report(0, wanted.length, 'Clearing previous offline data...');
      var parsedMeta = null, counts = { files: 0, drawings: 0, manuals: 0, procedurePdfs: 0 };
      return idbClearAll().then(function () {
        var idx = 0;
        function next() {
          if (idx >= wanted.length) return Promise.resolve();
          var e = wanted[idx++];
          report(idx, wanted.length, e.name);
          var isPdf = e.name.indexOf('drawings/') === 0 || e.name.indexOf('manuals/') === 0 || e.name.indexOf('procedures/') === 0;
          var isPng = e.name.slice(-4).toLowerCase() === '.png';
          var mime = isPdf ? 'application/pdf' : isPng ? 'image/png' : 'text/plain;charset=utf-8';
          return extractEntryBlob(file, e, mime).then(function (blob) {
            if (e.name === 'manifest_data.json') {
              return blob.text().then(function (txt) {
                try { parsedMeta = JSON.parse(txt); } catch (x) {}
              });
            }
            if (isPdf) {
              if (e.name.indexOf('drawings/') === 0) counts.drawings++;
              else if (e.name.indexOf('manuals/') === 0) counts.manuals++;
              else counts.procedurePdfs++;
              return idbPut('pdfs', e.name, blob);
            }
            counts.files++;
            if (isPng) return idbPut('files', e.name, blob);
            return blob.text().then(function (txt) { return idbPut('files', e.name, txt); });
          }).then(next);
        }
        return next();
      }).then(function () {
        var info = {
          filename: file.name || 'firstcheck-web-data.zip',
          importedAt: new Date().toISOString().slice(0, 16).replace('T', ' '),
          version: (parsedMeta && parsedMeta.version) || '0.15',
          builtAt: (parsedMeta && parsedMeta.built_at) || '',
          machines: (parsedMeta && parsedMeta.machines) || 0,
          alarms: (parsedMeta && parsedMeta.alarms) || 0,
          drawings: counts.drawings,
          manuals: counts.manuals,
          procedurePdfs: counts.procedurePdfs,
          files: counts.files,
        };
        return idbPut('meta', 'info', info).then(function () { return refreshIndex(); }).then(function () { return info; });
      });
    });
  }

  function clearData() {
    return idbClearAll().then(function () { return refreshIndex(); });
  }

  var pdfJsPromise = null;
  function ensurePdfJs() {
    if (window.pdfjsLib) {
      window.pdfjsLib.GlobalWorkerOptions.workerSrc = './vendor/pdfjs/pdf.worker.min.js';
      return Promise.resolve(window.pdfjsLib);
    }
    if (pdfJsPromise) return pdfJsPromise;
    pdfJsPromise = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = './vendor/pdfjs/pdf.min.js';
      s.onload = function () {
        if (!window.pdfjsLib) { pdfJsPromise = null; reject(new Error('PDF.js failed to initialize.')); return; }
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = './vendor/pdfjs/pdf.worker.min.js';
        resolve(window.pdfjsLib);
      };
      s.onerror = function () { pdfJsPromise = null; reject(new Error('Could not load PDF.js library.')); };
      document.head.appendChild(s);
    });
    return pdfJsPromise;
  }

  function showPdfModal(title, page, blob, url) {
    var old = document.getElementById('pdfModal');
    if (old && old._cleanup) old._cleanup();
    if (old) old.remove();
    var startPage = Math.max(1, parseInt(page, 10) || 1);
    var curPage = startPage, totalPages = 0, pdfDoc = null, renderTask = null, renderSeq = 0;
    var scale = 1, fitMode = true, closed = false;
    var fullUrl = url + (startPage > 1 ? '#page=' + startPage : '');
    var safeTitle = String(title || 'PDF').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    var modal = document.createElement('div');
    modal.id = 'pdfModal';
    modal.className = 'pdf-modal';
    modal.innerHTML =
      '<div class="pdf-bar">' +
        '<div class="pdf-top">' +
          '<strong class="pdf-title">' + safeTitle + '</strong>' +
          '<div class="pdf-actions">' +
            '<a class="pdf-open" id="pdfRaw" href="' + fullUrl + '" target="_blank" rel="noopener">Open raw PDF</a>' +
            '<button type="button" id="pdfClose">Close</button>' +
          '</div>' +
        '</div>' +
        '<div class="pdf-controls">' +
          '<div class="pdf-nav">' +
            '<button type="button" id="pdfPrev" aria-label="Previous page">&lsaquo; Prev</button>' +
            '<label class="pdf-page-box"><input type="number" id="pdfPage" min="1" inputmode="numeric" value="' + startPage + '" aria-label="Page number"><span>/ <span id="pdfTotal">&hellip;</span></span></label>' +
            '<button type="button" id="pdfNext" aria-label="Next page">Next &rsaquo;</button>' +
          '</div>' +
          '<div class="pdf-zoom">' +
            '<button type="button" id="pdfZoomOut" aria-label="Zoom out">&minus;</button>' +
            '<button type="button" id="pdfZoomFit" aria-label="Fit width">Fit</button>' +
            '<button type="button" id="pdfZoomIn" aria-label="Zoom in">+</button>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="pdf-stage" id="pdfStage">' +
        '<div class="pdf-status" id="pdfStatus">Loading page ' + startPage + '&hellip;</div>' +
        '<canvas id="pdfCanvas"></canvas>' +
      '</div>';
    document.body.appendChild(modal);

    var stage = modal.querySelector('#pdfStage');
    var canvas = modal.querySelector('#pdfCanvas');
    var statusEl = modal.querySelector('#pdfStatus');
    var prevBtn = modal.querySelector('#pdfPrev');
    var nextBtn = modal.querySelector('#pdfNext');
    var pageInput = modal.querySelector('#pdfPage');
    var totalEl = modal.querySelector('#pdfTotal');
    var rawLink = modal.querySelector('#pdfRaw');
    var zoomOutBtn = modal.querySelector('#pdfZoomOut');
    var zoomFitBtn = modal.querySelector('#pdfZoomFit');
    var zoomInBtn = modal.querySelector('#pdfZoomIn');

    function syncControls() {
      pageInput.value = String(curPage);
      if (totalPages) {
        pageInput.max = String(totalPages);
        totalEl.textContent = String(totalPages);
        prevBtn.disabled = curPage <= 1;
        nextBtn.disabled = curPage >= totalPages;
      }
      rawLink.href = url + (curPage > 1 ? '#page=' + curPage : '');
    }

    function renderPage(num) {
      if (!pdfDoc || closed) return;
      curPage = Math.max(1, Math.min(totalPages, parseInt(num, 10) || 1));
      syncControls();
      var seq = ++renderSeq;
      if (renderTask) {
        try { renderTask.cancel(); } catch (e) {}
        renderTask = null;
      }
      statusEl.textContent = 'Rendering page ' + curPage + ' of ' + totalPages + '...';
      statusEl.hidden = false;
      pdfDoc.getPage(curPage).then(function (pdfPage) {
        if (closed || seq !== renderSeq) return;
        var baseVp = pdfPage.getViewport({ scale: 1 });
        if (fitMode) {
          var avail = Math.max(240, (stage.clientWidth || window.innerWidth) - 24);
          scale = Math.max(0.25, Math.min(3.5, avail / baseVp.width));
        }
        var vp = pdfPage.getViewport({ scale: scale });
        // Cap canvas pixel area for iOS Safari memory limits (~12M pixels max)
        var maxPixels = 12000000;
        var dpr = Math.min(window.devicePixelRatio || 1, 2.5);
        var area = vp.width * vp.height;
        if (area * dpr * dpr > maxPixels) dpr = Math.max(1, Math.sqrt(maxPixels / Math.max(1, area)));
        var renderVp = pdfPage.getViewport({ scale: scale * dpr });
        canvas.width = Math.max(1, Math.floor(renderVp.width));
        canvas.height = Math.max(1, Math.floor(renderVp.height));
        canvas.style.width = Math.max(1, Math.round(vp.width)) + 'px';
        canvas.style.height = Math.max(1, Math.round(vp.height)) + 'px';
        var ctx = canvas.getContext('2d', { alpha: false });
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        var task = pdfPage.render({ canvasContext: ctx, viewport: renderVp });
        renderTask = task;
        return task.promise.then(function () {
          if (closed || seq !== renderSeq) return;
          renderTask = null;
          statusEl.hidden = true;
          stage.scrollTop = 0;
        });
      }).catch(function (err) {
        if (closed || seq !== renderSeq) return;
        if (err && err.name === 'RenderingCancelledException') return;
        statusEl.textContent = 'Could not render page ' + curPage + '. Tap "Open raw PDF" above.';
        statusEl.hidden = false;
      });
    }

    function onKey(e) {
      if (closed) return;
      if (e.key === 'Escape') { close(); return; }
      if (document.activeElement === pageInput) return;
      if (e.key === 'ArrowLeft' && curPage > 1) renderPage(curPage - 1);
      else if (e.key === 'ArrowRight' && totalPages && curPage < totalPages) renderPage(curPage + 1);
    }

    function onResize() {
      if (!closed && pdfDoc && fitMode) renderPage(curPage);
    }

    function close() {
      if (closed) return;
      closed = true;
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', onResize);
      if (renderTask) { try { renderTask.cancel(); } catch (e) {} renderTask = null; }
      if (pdfDoc) { try { pdfDoc.destroy(); } catch (e) {} pdfDoc = null; }
      modal.remove();
    }

    modal._cleanup = close;
    modal.querySelector('#pdfClose').onclick = close;
    prevBtn.onclick = function () { if (curPage > 1) renderPage(curPage - 1); };
    nextBtn.onclick = function () { if (totalPages && curPage < totalPages) renderPage(curPage + 1); };
    pageInput.onchange = function () { renderPage(pageInput.value); };
    pageInput.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); renderPage(pageInput.value); pageInput.blur(); } };
    zoomOutBtn.onclick = function () { fitMode = false; scale = Math.max(0.25, scale * 0.8); renderPage(curPage); };
    zoomInBtn.onclick = function () { fitMode = false; scale = Math.min(4.0, scale * 1.25); renderPage(curPage); };
    zoomFitBtn.onclick = function () { fitMode = true; renderPage(curPage); };
    document.addEventListener('keydown', onKey);
    window.addEventListener('resize', onResize);

    ensurePdfJs().then(function (pdfjsLib) {
      if (closed) return;
      return blob.arrayBuffer().then(function (buf) {
        if (closed) return;
        return pdfjsLib.getDocument({ data: new Uint8Array(buf) }).promise;
      });
    }).then(function (doc) {
      if (closed || !doc) { if (doc) doc.destroy(); return; }
      pdfDoc = doc;
      totalPages = doc.numPages || 1;
      renderPage(startPage);
    }).catch(function (err) {
      if (closed) return;
      statusEl.textContent = 'PDF viewer unavailable (' + ((err && err.message) || 'error') + '). Tap "Open raw PDF" above.';
      statusEl.hidden = false;
    });
  }

  function openPdf(storeKey, title, page) {
    idbGet('pdfs', storeKey).then(function (blob) {
      if (!blob) {
        alert('PDF not found in loaded package. Load firstcheck-web-full.zip to include drawings and manuals.');
        return;
      }
      var url = URL.createObjectURL(blob);
      blobUrls.push(url);
      showPdfModal(title, page || 1, blob, url);
    }).catch(function () {
      alert('Could not open PDF from local storage.');
    });
  }

  // Provide the same bridge interface that Android WebView exposes (window.BarrosApp)
  if (!window.BarrosApp) {
    window.BarrosApp = {
      isWeb: true,
      hasDrawing: function (machine) { return drawingSet.has(machine); },
      openDrawing: function (machine, page) { openPdf('drawings/' + machine + '.pdf', machine + ' Drawing', page || 1); },
      hasManual: function (id) { return manualSet.has(id); },
      openManual: function (id, page) { openPdf('manuals/' + id + '.pdf', 'Manual ' + id, page || 1); },
      hasProcedurePdf: function (id) { return procedurePdfSet.has(id); },
      openProcedurePdf: function (id, title) { openPdf('procedures/' + id + '.pdf', title || ('Procedure ' + id), 1); },
      copyLocation: function (text) {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).catch(function () {});
        }
      }
    };
  }

  return {
    init: init,
    isReady: function () { return ready; },
    meta: function () { return metaInfo; },
    loadScript: loadScript,
    importZip: importZip,
    clearData: clearData,
    pictureUrl: function (name) { return picUrls[name] || ('data/pictures/' + name + '.png'); }
  };
})();
