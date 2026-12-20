/* Skin and theme switcher for the project site (spec #218, ticket #225).
   Dependency-free. The choice lives in localStorage only (no cookies). With
   JS off the markup stays on Classic + Auto, which is the fallback. */
(function () {
  var KEY = 'retrobb-site-skin';
  var SKINS = ['classic', 'midnight', 'silver'];
  var MODES = ['light', 'dark', 'auto'];
  var LABELS = { classic: 'Classic', midnight: 'Midnight', silver: 'Silver', light: 'Light', dark: 'Dark', auto: 'Auto' };

  function load() {
    var v = {};
    try { v = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { v = {}; }
    return {
      skin: SKINS.indexOf(v.skin) < 0 ? 'classic' : v.skin,
      mode: MODES.indexOf(v.mode) < 0 ? 'auto' : v.mode
    };
  }
  function save(c) {
    try { localStorage.setItem(KEY, JSON.stringify(c)); } catch (e) { /* storage blocked: choice lasts this page only */ }
  }
  function apply(c) {
    var keep = document.body.className.split(/\s+/).filter(function (n) { return n && !/^(skin|theme)-/.test(n); });
    keep.push('skin-' + c.skin, 'theme-' + c.mode);
    document.body.className = keep.join(' ');
  }
  /* One "Name: A B C" group; the current choice is <b class="on">, the rest
     are link-styled buttons, the same markup as the board's strip. */
  function group(name, values, key, choice) {
    var span = document.createElement('span');
    span.className = 'switchgroup';
    span.appendChild(document.createTextNode(name + ': '));
    values.forEach(function (v, i) {
      var el;
      if (v === choice[key]) {
        el = document.createElement('b');
        el.className = 'on';
        el.textContent = LABELS[v];
        el.setAttribute('aria-current', 'true');
      } else {
        el = document.createElement('button');
        el.type = 'button';
        el.className = 'switchbtn';
        el.textContent = LABELS[v];
        el.setAttribute('aria-pressed', 'false');
        el.addEventListener('click', function () { choice[key] = v; apply(choice); save(choice); render(); });
      }
      if (i > 0) { span.appendChild(document.createTextNode(' ')); }
      span.appendChild(el);
    });
    return span;
  }
  function render() {
    strip.textContent = '';
    strip.appendChild(group('Skin', SKINS, 'skin', choice));
    strip.appendChild(document.createTextNode(' \u00b7 '));
    strip.appendChild(group('Theme', MODES, 'mode', choice));
  }

  var strip;
  var choice = load();
  apply(choice);
  document.addEventListener('DOMContentLoaded', function () {
    var nav = document.querySelector('.navrow');
    if (!nav) { return; }
    strip = document.createElement('div');
    strip.className = 'skinswitch';
    render();
    nav.insertBefore(strip, nav.firstChild);
  });
})();
