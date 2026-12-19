/* Skin and mode switcher for the project site (spec #218, ticket #225).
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
  function select(name, values, current, onchange) {
    var label = document.createElement('label');
    var sel = document.createElement('select');
    values.forEach(function (v) {
      var o = document.createElement('option');
      o.value = v; o.textContent = LABELS[v]; o.selected = v === current;
      sel.appendChild(o);
    });
    sel.addEventListener('change', function () { onchange(sel.value); });
    label.appendChild(document.createTextNode(name + ' '));
    label.appendChild(sel);
    return label;
  }

  var choice = load();
  apply(choice);
  document.addEventListener('DOMContentLoaded', function () {
    var nav = document.querySelector('.navrow');
    if (!nav) { return; }
    var bar = document.createElement('span');
    bar.className = 'skinbar';
    bar.appendChild(select('Skin', SKINS, choice.skin, function (v) { choice.skin = v; apply(choice); save(choice); }));
    bar.appendChild(select('Mode', MODES, choice.mode, function (v) { choice.mode = v; apply(choice); save(choice); }));
    nav.insertBefore(bar, nav.firstChild);
  });
})();
