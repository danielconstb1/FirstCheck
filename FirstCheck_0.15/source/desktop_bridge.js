/* FirstCheck Windows desktop bridge.
   Loaded in place of web_store.js so window.BARROS_STORE stays undefined (hiding .zip import UI)
   while exposing the same window.BarrosApp interface for PDF.js modal viewing over 127.0.0.1. */
(function () {
  'use strict';
  var assets = window.__FIRSTCHECK_ASSETS__ || {};
  var drawingSet = new Set(Array.isArray(assets.drawings) ? assets.drawings : []);
  var manualSet = new Set(Array.isArray(assets.manuals) ? assets.manuals : []);

  function ping() {
    try {
      fetch('/api/ping', { cache: 'no-store' }).catch(function () {});
    } catch (e) {}
  }
  ping();
  setInterval(ping, 4000);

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

  function showPdfModal(title, page, url) {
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
        statusEl.textContent = 'Could not render page ' + curPage + '. Click "Open raw PDF" above.';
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
      return pdfjsLib.getDocument({ url: url }).promise;
    }).then(function (doc) {
      if (closed || !doc) { if (doc) doc.destroy(); return; }
      pdfDoc = doc;
      totalPages = doc.numPages || 1;
      renderPage(startPage);
    }).catch(function (err) {
      if (closed) return;
      statusEl.textContent = 'PDF viewer unavailable (' + ((err && err.message) || 'error') + '). Click "Open raw PDF" above.';
      statusEl.hidden = false;
    });
  }

  function copyFallback(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    } catch (e) {}
  }

  window.BarrosApp = {
    isDesktop: true,
    hasDrawing: function (machine) { return drawingSet.has(machine); },
    openDrawing: function (machine, page) {
      showPdfModal(machine + ' Drawing', page || 1, '/drawings/' + encodeURIComponent(machine) + '.pdf');
    },
    hasManual: function (id) { return manualSet.has(id); },
    openManual: function (id, page) {
      showPdfModal('Manual ' + id, page || 1, '/manuals/' + encodeURIComponent(id) + '.pdf');
    },
    copyLocation: function (text) {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).catch(function () { copyFallback(text); });
      } else {
        copyFallback(text);
      }
    }
  };
})();
