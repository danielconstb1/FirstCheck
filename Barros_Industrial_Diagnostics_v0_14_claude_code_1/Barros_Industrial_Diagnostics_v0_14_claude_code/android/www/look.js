/* Color and light or dark screen, chosen on the phone and kept there. */
var LOOK = (function () {
  'use strict';
  var COLORS = [['#4db8ff', 'Blue', '#0b5c94'], ['#ffd000', 'Yellow', '#6e5700'], ['#35e0a1', 'Green', '#00663f'], ['#ff8a3d', 'Orange', '#964200'], ['#b69cff', 'Violet', '#5a3fb0']];
  var now = { c: 0, m: 'dark' };
  try { var x = JSON.parse(localStorage.getItem('look')); if (x && COLORS[x.c]) now = { c: x.c, m: x.m === 'light' ? 'light' : 'dark' }; } catch (e) { /* the first look */ }
  function apply() {
    var r = document.documentElement, c = COLORS[now.c], n = parseInt(c[0].slice(1), 16); r.setAttribute('data-mode', now.m);
    r.style.setProperty('--accent', c[0]); r.style.setProperty('--rgb', [n >> 16, n >> 8 & 255, n & 255].join(',')); r.style.setProperty('--accenttext', now.m === 'light' ? c[2] : c[0]);
  }
  function set(c, m) { if (c !== null) now.c = c; if (m) now.m = m; try { localStorage.setItem('look', JSON.stringify(now)); } catch (e) { /* until the app closes */ } apply(); }
  apply(); return { colors: COLORS, now: now, set: set };
})();
