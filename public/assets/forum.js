// RetroBB tiny JS: BBCode toolbar + quote buttons + user dropdown + compose guard. No deps.
// Compose guard: composers (PM, reply, new topic, post edit) warn on
// navigating away with unsent changes (compared against the values present at page load, so a
// prefilled reply quote doesn't count until edited). Submitting (Send or
// Save draft) persists the content, so no warning after that.
document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('form[data-compose-guard]');
  if (!form) return;
  const fields = () => Array.from(form.querySelectorAll('input[name="to"], input[name="subject"], input[name="title"], textarea[name="body"]'));
  const snapshot = () => fields().map((f) => f.value).join('\n');
  const initial = snapshot();
  let submitted = false;
  form.addEventListener('submit', () => { submitted = true; });
  // Back after sending restores the page: guard it again.
  window.addEventListener('pageshow', (ev) => { if (ev.persisted) submitted = false; });
  window.addEventListener('beforeunload', (ev) => {
    if (!submitted && snapshot() !== initial) {
      ev.preventDefault();
    }
  });
});
// Double-submit guard (flood): the first click wins. A second click while
// the request is in flight would create a duplicate post/PM/report/topic.
// Confirmation text lives in data-confirm, so server data never enters JS.
// Cancelled confirms set defaultPrevented before we run.
document.addEventListener('submit', (ev) => {
  const form = ev.target;
  if (!(form instanceof HTMLFormElement) || ev.defaultPrevented) {
    return;
  }
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
    ev.preventDefault();
    return;
  }
  if (form.dataset.submitted === '1') {
    ev.preventDefault();
    return;
  }
  form.dataset.submitted = '1';
  form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach((b) => {
    b.disabled = true;
  });
});
// A cached page restore (Back button) brings back the submitted flag and
// the disabled buttons with it — clear both so the form works again.
window.addEventListener('pageshow', (ev) => {
  if (!ev.persisted) {
    return;
  }
  document.querySelectorAll('form[data-submitted]').forEach((form) => {
    delete form.dataset.submitted;
    form.querySelectorAll('button:disabled, input:disabled').forEach((b) => {
      b.disabled = false;
    });
  });
});
// User dropdown (alerts/messages): click toggles for touch, Esc/outside closes.
// (Hover/focus-within reveals it with no JS via CSS.)
document.addEventListener('click', (ev) => {
  const wrap = document.querySelector('.dropwrap');
  if (!wrap) return;
  const btn = ev.target.closest('#userdrop-btn');
  if (btn) {
    const open = wrap.classList.toggle('open');
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    return;
  }
  if (!ev.target.closest('.dropwrap')) {
    wrap.classList.remove('open');
    document.getElementById('userdrop-btn')?.setAttribute('aria-expanded', 'false');
  }
});
document.addEventListener('keydown', (ev) => {
  if (ev.key !== 'Escape') return;
  document.querySelector('.dropwrap')?.classList.remove('open');
  document.getElementById('userdrop-btn')?.setAttribute('aria-expanded', 'false');
});
// Quote button: append [quote=user]...[/quote] to the reply box.
document.addEventListener('click', (ev) => {
  const q = ev.target.closest('.quotebtn');
  if (!q) return;
  const bit = q.closest('.postbit');
  const ta = document.getElementById('replybox-ta');
  if (!bit || !ta) return;
  const user = bit.getAttribute('data-username') || 'user';
  // The BBCode source; imported rows without one fall back to the text.
  const body = q.dataset.quote || (bit.querySelector('.postright')?.innerText || '').trim();
  const ins = '[quote=' + user + ']' + body + '[/quote]\n';
  ta.value = (ta.value ? ta.value.replace(/\s+$/, '') + '\n\n' : '') + ins;
  ta.focus();
  document.getElementById('reply')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
});
// Shared caret insertion (issue #29): formatting buttons wrap the selection,
// the emoji path replaces it. Missing selection APIs append at the end of the
// existing value — it never replaces or clears it. The caret lands just after
// the inserted text, and an input event keeps the compose guard observing.
function insertAtCaret(ta, beforeText, afterText, keepSelection) {
  const val = ta.value || '';
  const hasSel = ta.selectionStart !== null && ta.selectionStart !== undefined &&
    ta.selectionEnd !== null && ta.selectionEnd !== undefined;
  const start = hasSel ? ta.selectionStart : val.length;
  const end = hasSel ? ta.selectionEnd : val.length;
  const sel = keepSelection ? val.slice(start, end) : '';
  ta.value = val.slice(0, start) + beforeText + sel + afterText + val.slice(end);
  const caret = start + beforeText.length + sel.length + afterText.length;
  ta.focus();
  try {
    ta.selectionStart = ta.selectionEnd = caret;
  } catch (err) { /* older browsers: caret stays where focus put it */ }
  ta.dispatchEvent(new Event('input', { bubbles: true }));
}
document.addEventListener('click', (ev) => {
  const btn = ev.target.closest('[data-bb]');
  if (!btn) return;
  const form = btn.closest('form');
  const ta = form ? form.querySelector('textarea') : document.querySelector('textarea');
  if (!ta) return;
  const snippet = btn.getAttribute('data-bb') || '';
  const half = Math.floor(snippet.length / 2);
  insertAtCaret(ta, snippet.slice(0, half), snippet.slice(half), true);
});
// Emoji picker (issue #29): the toggle, category row and grids come from one
// shared partial per composer; every lookup is scoped to the nearest
// toolbar/form so a page with several composers stays unique. A textarea
// keeps its selection while unfocused, so the caret normally survives the
// blur of opening the panel; the snapshot covers browsers that drop it.
let emojiSnap = null;
function emojiBar(el) {
  return el.closest('.bbtoolbar');
}
function emojiPanelFor(bar) {
  return bar ? bar.querySelector('.emoji-panel') : null;
}
function emojiToggleFor(bar) {
  return bar ? bar.querySelector('.emojibtn') : null;
}
function emojiTaFor(bar) {
  const form = bar ? bar.closest('form') : null;
  return form ? form.querySelector('textarea') : null;
}
function emojiGridButtons(grid) {
  return Array.from(grid.querySelectorAll('[data-emoji]'));
}
function emojiActiveGrid(panel) {
  return panel.querySelector('.emoji-grid:not([hidden])') || panel.querySelector('.emoji-grid');
}
function emojiRove(grid, btn) {
  emojiGridButtons(grid).forEach((b) => { b.tabIndex = (b === btn) ? 0 : -1; });
}
function emojiFocusTa(bar) {
  const ta = emojiTaFor(bar);
  if (!ta) return;
  ta.focus();
  try {
    if ((ta.selectionStart === null || ta.selectionStart === undefined) && emojiSnap && emojiSnap.ta === ta) {
      ta.selectionStart = ta.selectionEnd = emojiSnap.start;
    }
  } catch (err) { /* older browsers */ }
}
function emojiCloseBar(bar) {
  const panel = emojiPanelFor(bar);
  if (!panel || panel.hidden) return;
  panel.hidden = true;
  const toggle = emojiToggleFor(bar);
  if (toggle) toggle.setAttribute('aria-expanded', 'false');
}
function emojiOpenBar(bar) {
  const panel = emojiPanelFor(bar);
  const toggle = emojiToggleFor(bar);
  const ta = emojiTaFor(bar);
  if (!panel || !toggle || !ta) return;
  document.querySelectorAll('.emoji-panel').forEach((p) => {
    if (p !== panel && !p.hidden) emojiCloseBar(emojiBar(p));
  });
  try {
    emojiSnap = { ta, start: ta.selectionStart, end: ta.selectionEnd, top: ta.scrollTop };
  } catch (err) { emojiSnap = null; }
  panel.hidden = false;
  toggle.setAttribute('aria-expanded', 'true');
  const grid = emojiActiveGrid(panel);
  const first = grid ? emojiGridButtons(grid)[0] : null;
  if (first && grid) {
    emojiRove(grid, first);
    first.focus();
  }
}
function emojiActivate(btn, viaKeyboard) {
  const bar = emojiBar(btn);
  const ta = emojiTaFor(bar);
  if (!ta) return;
  const glyph = btn.getAttribute('data-emoji') || '';
  // Emoji never goes through the formatting attribute: that handler halves
  // the string to find its closing half, which would cut a surrogate pair.
  // Restore the open-time snapshot first when this browser dropped selection.
  let usedSnap = false;
  try {
    if ((ta.selectionStart === null || ta.selectionStart === undefined) && emojiSnap && emojiSnap.ta === ta) {
      ta.selectionStart = emojiSnap.start;
      ta.selectionEnd = emojiSnap.end;
      usedSnap = true;
    }
  } catch (err) { /* older browsers */ }
  insertAtCaret(ta, glyph, '', false);
  try {
    if (usedSnap && emojiSnap) ta.scrollTop = emojiSnap.top;
    emojiSnap = { ta, start: ta.selectionStart, end: ta.selectionEnd, top: ta.scrollTop };
  } catch (err) { /* older browsers */ }
  if (viaKeyboard) {
    const grid = btn.closest('.emoji-grid');
    if (grid) emojiRove(grid, btn);
    btn.focus();
  }
  // pointer picks return focus to the textarea via insertAtCaret; the panel
  // stays open either way so several emoji can be picked in a row.
}
function emojiMove(btn, key) {
  const grid = btn.closest('.emoji-grid');
  const btns = emojiGridButtons(grid);
  const idx = btns.indexOf(btn);
  if (idx < 0) return;
  let target = null;
  if (key === 'Home') {
    target = btns[0];
  } else if (key === 'End') {
    target = btns[btns.length - 1];
  } else if (key === 'ArrowLeft' || key === 'ArrowRight') {
    const rowTop = btn.offsetTop;
    const row = btns.filter((b) => b.offsetTop === rowTop);
    const at = row.indexOf(btn);
    target = row[(at + (key === 'ArrowRight' ? 1 : row.length - 1)) % row.length];
  } else if (key === 'ArrowUp' || key === 'ArrowDown') {
    const top = btns[0].offsetTop;
    let cols = 0;
    while (cols < btns.length && btns[cols].offsetTop === top) cols++;
    cols = Math.max(1, cols);
    target = btns[Math.min(btns.length - 1, Math.max(0, idx + (key === 'ArrowDown' ? cols : -cols)))];
  }
  if (target) {
    emojiRove(grid, target);
    target.focus();
  }
}
document.addEventListener('click', (ev) => {
  const toggle = ev.target.closest('.emojibtn');
  if (toggle) {
    const bar = emojiBar(toggle);
    const panel = emojiPanelFor(bar);
    if (panel && panel.hidden) emojiOpenBar(bar);
    else if (bar) emojiCloseBar(bar);
    return;
  }
  const cat = ev.target.closest('[data-emoji-cat]');
  if (cat) {
    const panel = cat.closest('.emoji-panel');
    if (!panel) return;
    panel.querySelectorAll('[data-emoji-cat]').forEach((b) => {
      b.setAttribute('aria-pressed', b === cat ? 'true' : 'false');
    });
    panel.querySelectorAll('.emoji-grid').forEach((g) => {
      g.hidden = g.getAttribute('data-emoji-category') !== cat.getAttribute('data-emoji-cat');
    });
    const grid = emojiActiveGrid(panel);
    const first = grid ? emojiGridButtons(grid)[0] : null;
    if (first && grid) emojiRove(grid, first);
    return; // focus stays on the category button
  }
  const pick = ev.target.closest('[data-emoji]');
  if (pick) emojiActivate(pick, false);
});
// A pointer press outside the panel (other than on the toggle) closes it:
// focus that was inside the panel moves to the textarea, otherwise the
// press's own target keeps focus so tapping the textarea just types.
document.addEventListener('pointerdown', (ev) => {
  if (ev.target.closest('.emoji-panel') || ev.target.closest('.emojibtn')) return;
  document.querySelectorAll('.emoji-panel').forEach((panel) => {
    if (panel.hidden) return;
    const bar = emojiBar(panel);
    const hadFocus = panel.contains(document.activeElement);
    emojiCloseBar(bar);
    if (hadFocus) emojiFocusTa(bar);
  });
});
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') {
    document.querySelectorAll('.emoji-panel').forEach((panel) => {
      if (panel.hidden) return;
      const bar = emojiBar(panel);
      emojiCloseBar(bar);
      emojiFocusTa(bar);
    });
    return;
  }
  const panel = ev.target.closest ? ev.target.closest('.emoji-panel') : null;
  if (!panel) return;
  if (ev.key === 'Tab') {
    emojiCloseBar(emojiBar(panel)); // not trapped: focus leaves, panel shuts
    return;
  }
  const btn = ev.target.closest('[data-emoji]');
  if (!btn) return;
  if (ev.key === 'Enter' || ev.key === ' ') {
    ev.preventDefault();
    emojiActivate(btn, true);
  } else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight' ||
    ev.key === 'ArrowUp' || ev.key === 'ArrowDown' ||
    ev.key === 'Home' || ev.key === 'End') {
    ev.preventDefault();
    emojiMove(btn, ev.key);
  }
});
// Bulk moderation selection (#66): the header tick mirrors every topic
// checkbox in the same form.
document.addEventListener('change', (ev) => {
  const all = ev.target.closest ? ev.target.closest('[data-bulk-all]') : null;
  if (!all || !all.form) return;
  all.form.querySelectorAll('input[name="topic_ids[]"]').forEach((b) => {
    b.checked = all.checked;
  });
});
// Reactions: post in the background and repaint this post's counts, so the
// page doesn't reload or jump to the top. Any failure falls back to the
// normal form submit (which redirects back to the same page and post).
document.addEventListener('submit', (ev) => {
  const form = ev.target;
  if (!(form instanceof HTMLFormElement) || !form.dataset.react || ev.defaultPrevented) {
    return;
  }
  ev.stopImmediatePropagation();
  ev.preventDefault();
  if (form.dataset.busy === '1') {
    return;
  }
  form.dataset.busy = '1';
  const body = new FormData(form);
  body.append('inplace', '1');
  fetch(form.action, {
    method: 'POST',
    body,
    credentials: 'same-origin',
  }).then((r) => {
    if (!r.ok || !(r.headers.get('Content-Type') || '').includes('json')) throw new Error('react');
    return r.json();
  }).then((data) => {
    document.querySelectorAll('form[data-react="' + form.dataset.react + '"] button[data-kind]').forEach((b) => {
      const n = (data.counts && data.counts[b.dataset.kind]) || 0;
      b.textContent = b.dataset.emoji + (n ? ' ' + n : '');
    });
    delete form.dataset.busy;
  }).catch(() => {
    delete form.dataset.busy;
    HTMLFormElement.prototype.submit.call(form);
  });
}, true);
// Exact times (local_time_html()): show them in the reader's own timezone,
// naming it. The server text already names the board's, so it stays when the
// date cannot be read. Runs at once: this script loads after the content.
document.querySelectorAll('time[data-local-time]').forEach((el) => {
  const when = new Date(el.dateTime);
  if (Number.isNaN(when.getTime())) return;
  el.textContent = when.toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
  });
});
