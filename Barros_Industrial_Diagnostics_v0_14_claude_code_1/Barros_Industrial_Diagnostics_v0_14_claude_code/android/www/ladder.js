/* Ladder network -> SVG. Same geometry and rules as ladder_view.draw_ladder in the PC program. */
var LADDER = (function () {
  'use strict';
  var W = 184, H = 164, INK = '#20252b', RED = '#a12429', MUTED = '#536170', NOTE = '#1f4e79';
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function wrap(text, chars, max) {
    var lines = [], line = '';
    String(text).split(/\s+/).forEach(function (w) {
      while (w.length > chars) { if (line) { lines.push(line); line = ''; } lines.push(w.slice(0, chars)); w = w.slice(chars); }
      if (line && (line + ' ' + w).length > chars) { lines.push(line); line = w; } else line = line ? line + ' ' + w : w;
    });
    if (line) lines.push(line);
    if (lines.length > max) { lines = lines.slice(0, max); lines[max - 1] = lines[max - 1].slice(0, chars - 1) + '…'; }
    return lines;
  }
  var COMPARE = ['==', '<>', '>=', '<=', '>', '<'], CHARS = 30, HEAD = 27, TIA = /^DB\d+\.(?!DB[XBWD]\d)/, FANUC_BOX = /^(EQB|NEB)  \(/;
  /* 'DB1200.Movements[83].Status[1].Stuck' -> [['DB1200.Movements[83].', 'Status[1]'], 'Stuck'] */
  function shortName(a) {
    var n = a.split('.'), k = n.length - 1, rows = [''], tail;
    while (k > 1 && n.slice(k - 1).join('.').length <= 22) k--;
    tail = n.slice(k).join('.');
    (n.slice(0, k).join('.').match(/[^.]+\.?/g) || []).forEach(function (x) { if (rows[rows.length - 1] && (rows[rows.length - 1] + x).length > HEAD) rows.push(''); rows[rows.length - 1] += x; });
    if (rows.length > 3) rows = [rows[0], '…', rows[rows.length - 1]];
    return [rows.map(function (x) { return x.length <= HEAD ? x : x.slice(0, HEAD - 1) + '…'; }), tail.length <= 22 ? tail : tail.slice(0, 21) + '…'];
  }
  function cellHeight(a) { return TIA.test(a) ? Math.max(H, 114 + 40 * (shortName(a)[0].length)) : H; }
  function cut(s) {      // long names are cut at '.', '_' or a capital
    var out = [];
    while (s.length > CHARS) {
      var k = 0, part = s.slice(0, CHARS);
      [/\./g, /[_ ]/g, /[a-z0-9](?=[A-Z])/g].some(function (p) { var m; while ((m = p.exec(part))) { var e = m.index + m[0].length; if (e > CHARS / 2) k = Math.max(k, e); } return k; });
      k = k || CHARS; out.push(s.slice(0, k)); s = s.slice(k);
    }
    return out.concat([s]);
  }
  function plainName(a, s) { return /^DB\d/.test(a) && s && s.indexOf('.') >= 0 ? s.slice(s.indexOf('.') + 1) || s : s || ''; }
  /* [[text, bold]] inside a Siemens box: value / >= / value, or the function and its operands */
  function boxLines(e, signals) {
    function operand(p) {
      var name = plainName(p, (signals[p] || {}).s), all = name ? [name, p] : [/^(OB|S?FB|S?FC)\d/.test(p) && p.indexOf('#') >= 0 ? p.slice(p.indexOf('#') + 1) || p : p];
      return [].concat.apply([], all.map(cut)).map(function (x) { return [x, 0]; });
    }
    if (COMPARE.indexOf(e[1].replace('NOT ', '')) >= 0 && e[2].length === 2) return operand(e[2][0]).concat([[e[1], 1]], operand(e[2][1]));
    return cut(e[1]).map(function (x) { return [x, 1]; }).concat([].concat.apply([], e[2].map(operand)));
  }
  var names = {};
  function size(e) {
    if (e[0] === 'contact') return [W, cellHeight(e[1])];
    if (e[0] === 'func' && !FANUC_BOX.test(e[1])) return [W + 56, Math.max(H, 16 * boxLines(e, names).length + 164)];
    if (e[0] !== 'series' && e[0] !== 'parallel') return [W, H];
    var s = e[1].map(size), ws = s.map(function (x) { return x[0]; }), hs = s.map(function (x) { return x[1]; });
    function sum(v) { return v.reduce(function (a, b) { return a + b; }, 0); }
    return e[0] === 'series' ? [sum(ws), Math.max.apply(null, hs)] : [Math.max.apply(null, ws) + 44, sum(hs)];
  }
  /* net: exported network; signals: address -> {s: symbol, c: comment}; mark: addresses drawn in red */
  function draw(net, signals, mark) {
    var out = [], hits = []; names = signals;
    function line(x1, y1, x2, y2, color, width) { out.push('<path d="M' + x1 + ' ' + y1 + 'L' + x2 + ' ' + y2 + '" stroke="' + (color || INK) + '" stroke-width="' + (width || 2) + '"/>'); }
    function text(x, y, s, px, color, bold, mono) { out.push('<text x="' + x + '" y="' + y + '" font-size="' + px + '" fill="' + (color || INK) + '" text-anchor="middle"' + (bold ? ' font-weight="700"' : '') + (mono ? ' class="mono"' : '') + '>' + esc(s) + '</text>'); }
    function note(cx, y, s) { wrap(s, 27, 4).forEach(function (l, i) { text(cx, y + 11 + i * 15, l, 12, NOTE); }); }
    function label(a, cx, mid, up, color) {
      var g = signals[a] || {}, inside = a.indexOf('#') > 0, local = inside || a.indexOf('VL') === 0, sym = plainName(a, g.s), below = inside ? '(local in ' + a.split('#')[0] + ')' : '(local)';
      if (local) wrap(sym || (inside ? a.slice(a.indexOf('#') + 1) : a), 24, 2).forEach(function (l, i, all) { text(cx, mid - up + 4 - (all.length - 1 - i) * 14, l, 13, color, 1, 1); });
      else if (TIA.test(a)) {
        var n = shortName(a), top = g.b ? [g.b] : n[0]; text(cx, mid - up + 4, n[1], 13, color, 1, 1);
        top.forEach(function (l, i) { text(cx, mid - up - 13 - (top.length - 1 - i) * 15, l, 12, MUTED); });
      } else { text(cx, mid - up + 5, a, a.length > 17 ? 13 : 15, color, 1, 1); if (sym) text(cx, mid - up - 13, sym.length > 26 ? sym.slice(0, 25) + '…' : sym, 12, MUTED); }
      if (g.c || local) note(cx, mid + 23, g.c || below);
      hits.push('<rect class="hit" data-a="' + esc(a) + '" x="' + (cx - W / 2 + 4) + '" y="' + (mid - H / 2 + 4) + '" width="' + (W - 8) + '" height="' + (H - 8) + '" rx="8" fill="transparent"/>');
    }
    function box(cx, mid, w, h) { out.push('<rect x="' + (cx - w) + '" y="' + (mid - h) + '" width="' + 2 * w + '" height="' + 2 * h + '" fill="#f2f5f7" stroke="' + INK + '" stroke-width="2"/>'); }
    function render(e, x, y) {
      var s = size(e), w = s[0], h = s[1], mid = y + h / 2, cx = x + w / 2, xx = x, yy = y;
      if (e[0] === 'contact') {
        line(x, mid, cx - 13, mid); line(cx + 13, mid, x + w, mid); line(cx - 13, mid - 15, cx - 13, mid + 15); line(cx + 13, mid - 15, cx + 13, mid + 15);
        if (e[2]) line(cx - 19, mid + 17, cx + 19, mid - 17);
        label(e[1], cx, mid, 28);
      } else if (e[0] === 'timer') {
        line(x, mid, cx - 59, mid); line(cx + 59, mid, x + w, mid); box(cx, mid, 59, 26); text(cx, mid - 5, 'TMRB ' + e[1], 13); text(cx, mid + 16, e[2] + ' ms', 13);
      } else if (e[0] === 'const') {
        line(x, mid, e[1] ? x + w : cx - 18, mid); if (!e[1]) line(cx + 18, mid, x + w, mid); text(cx, mid - 10, e[1] ? 'ALWAYS' : 'NEVER', 13, INK, 1);
      } else if (e[0] === 'func' && !FANUC_BOX.test(e[1])) {
        var rows = boxLines(e, signals), half = (16 * rows.length + 14) / 2, at = mid + half + 4;
        line(x, mid, cx - 108, mid); line(cx + 108, mid, x + w, mid); box(cx, mid, 108, half);
        rows.forEach(function (r, i) { text(cx, mid - half + 19 + 16 * i, r[0], r[1] ? 13 : 12, INK, r[1]); });
        var place = e[2].map(function (p) { return (signals[p] || {}).b; }).filter(function (b, i, all) { return b && all.indexOf(b) === i; }).join('  '); if (place) { text(cx, at + 11, place, 12, NOTE); at += 15; }
        var told = e[2].map(function (p) { return (signals[p] || {}).c; }).filter(Boolean).join(' / '); if (told) note(cx, at, told);
      } else if (e[0] === 'func') {
        line(x, mid, cx - 80, mid); line(cx + 80, mid, x + w, mid); box(cx, mid, 80, 30); text(cx, mid - 12, e[1], 13, INK, 1);
        e[2].forEach(function (p, i) { var g = signals[p] || {}; text(cx, mid + 5 + i * 16, (g.s ? g.s.slice(0, 15) + ' ' : '') + p, 12); });
        var c = e[2].map(function (p) { return (signals[p] || {}).c; }).filter(Boolean).join(' / '); if (c) note(cx, mid + 34, c);
      } else if (e[0] === 'series') {
        e[1].forEach(function (k) { var t = size(k); render(k, xx, y + (h - t[1]) / 2); xx += t[0]; });
      } else {
        var a = x + 22, b = x + w - 22, ys = [mid];
        e[1].forEach(function (k) {
          var t = size(k), cy = yy + t[1] / 2, left = a + (b - a - t[0]) / 2; ys.push(cy);
          line(a, cy, left, cy); render(k, left, yy); line(left + t[0], cy, b, cy); yy += t[1];
        });
        var lo = Math.min.apply(null, ys), hi = Math.max.apply(null, ys);
        line(x, mid, a, mid); line(b, mid, x + w, mid); line(a, lo, a, hi); line(b, lo, b, hi);
      }
    }
    var es = size(net.e), groups = [], top = 8;
    net.c.forEach(function (c) {      // consecutive outputs with the same branch condition are drawn once
      var k = JSON.stringify(c[2] || null), g = groups[groups.length - 1];
      if (g && g.k === k) g.c.push(c); else groups.push({ k: k, x: c[2], c: [c] });
    });
    var xw = 0, total = 0;
    groups.forEach(function (g) { var t = g.x ? size(g.x) : [0, 0]; g.step = Math.max.apply(null, g.c.map(function (c) { return cellHeight(c[0]); })); g.h = Math.max(g.c.length * g.step, t[1]); xw = Math.max(xw, t[0]); total += g.h; });
    var height = Math.max(es[1], total), base = top + height / 2, start = 26, end = start + es[0], branch = end + 28, cbar = branch + xw + (xw ? 24 : 0), right = cbar + 180;
    line(14, top + 6, 14, top + height - 6, INK, 3); line(right, top + 6, right, top + height - 6, INK, 3);
    line(14, base, start, base); render(net.e, start, top + (height - es[1]) / 2); line(end, base, branch, base);
    var y0 = top + (height - total) / 2, mids = [base];
    groups.forEach(function (g) {
      var gy = y0 + g.h / 2; mids.push(gy);
      if (g.x) { var t = size(g.x); render(g.x, branch, gy - t[1] / 2); line(branch + t[0], gy, cbar, gy); } else line(branch, gy, cbar, gy);
      var first = gy - (g.c.length - 1) * g.step / 2;
      if (g.c.length > 1) line(cbar, first, cbar, first + (g.c.length - 1) * g.step);
      g.c.forEach(function (c, i) {
        var cx = cbar + 90, cy = first + i * g.step, color = mark.indexOf(c[0]) >= 0 ? RED : INK;
        line(cbar, cy, cx - 18, cy); line(cx + 18, cy, right, cy);
        [[-1, 0], [1, 1]].forEach(function (d) { out.push('<path d="M' + (cx + d[0] * 11) + ' ' + (cy - 18) + 'A22 21 0 0 ' + d[1] + ' ' + (cx + d[0] * 11) + ' ' + (cy + 18) + '" fill="none" stroke="' + color + '" stroke-width="2"/>'); });
        text(cx, cy + 6, { SET: 'S', RST: 'R', WRT: '', 'WRT.NOT': '/', COPY: '=' }[c[1]] || '', 16, color, 1); label(c[0], cx, cy, 31, color);
      });
      y0 += g.h;
    });
    line(branch, Math.min.apply(null, mids), branch, Math.max.apply(null, mids));
    var w = right + 14, h = top + height + 8;
    return { w: w, h: h, svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + w + ' ' + h + '" width="' + w + '" height="' + h + '">' + out.join('') + hits.join('') + '</svg>' };
  }
  return { draw: draw, esc: esc };
})();
