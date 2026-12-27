# The UI pass

Run this browser pass on any ticket that changes markup, CSS or JS a visitor
sees. Ticket briefs can just say "run the UI pass". It exists because manual
browser criteria were left unverified on spec #125, and a later pass found
post lines of about 89 characters against a limit of 80.

## Automated pass

The matrix is checked by `scripts/uipass.py` as part of the gate:

```sh
sh scripts/gate.sh auto uipass
```

It drives Chromium across 1280, 760 and 360px in light and dark for Classic and
Midnight, checks the snippets below, and fails on any bad cell. CI installs
Playwright and runs it with the full gate. The manual steps below remain the
reference for diagnosing a failure or checking another board by hand.

## Manual pass

### 1. Start a throwaway board

From the repo root, with a namespace no other worktree holds (see AGENTS.md):

```sh
RETROBB_TEST_NS=37 sh scripts/testenv.sh     # board on http://localhost:81<ns>
```

Seeded: admin / admin123, topic `/topic/welcome-to-retrobb-read-this-first.t1`.
It never touches `retrobb_live` or the dev board on :8080.

### 2. The matrix

Check every snippet at **1280, 760 and 360px** wide, in **light and dark**, for
the **default skin and one other** (for example Classic and Midnight). Switch
with the Skin / Theme buttons in the page header, then confirm what is active:

```js
document.body.className   // e.g. "skin-classic theme-light"
```

Do not assume the starting state: a browser keeps its skin and theme between
boards. Reload after resizing. Run the snippets on the topic page above.

### 3. Snippets

Paste into the page console; each returns a JSON string.

### Horizontal overflow

Pass: `px` is 0 or less (a vertical scrollbar makes it negative) and `wide` is
empty.

```js
(() => {
  const name = e => e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : '');
  return JSON.stringify({
    px: document.documentElement.scrollWidth - innerWidth,
    wide: [...document.querySelectorAll('body *')]
      .filter(e => e.getBoundingClientRect().right > innerWidth + 0.5)
      .slice(0, 5).map(name),
  });
})()
```

### Smallest rendered text

Pass: `px` is 11 or more. Only elements that directly own non-empty text count.

```js
(() => {
  const name = e => e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : '');
  let min = { px: Infinity, el: null };
  for (const e of document.querySelectorAll('body *')) {
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) continue;
    const px = parseFloat(getComputedStyle(e).fontSize);
    if (px < min.px) min = { px, el: name(e) };
  }
  return JSON.stringify(min);
})()
```

### Post line length

Pass: `longest` is 80 or fewer characters. It appends a long paragraph of prose
to the text column (`.postright`, not `.postbody`, which is a two-column grid),
walks its words with a `Range`, groups them into lines by the top of their first
client rect, and removes the paragraph again.

```js
(() => {
  const p = document.createElement('p');
  p.textContent = 'The quick brown fox jumps over the lazy dog while the old modem screeches its way onto the board, and everybody agrees that a long paragraph of ordinary prose should wrap well before it reaches the far edge of the post body at any width. '.repeat(4);
  document.querySelector('.postright').appendChild(p);
  const node = p.firstChild, range = document.createRange(), lines = [];
  for (const m of node.data.matchAll(/\S+/g)) {
    range.setStart(node, m.index); range.setEnd(node, m.index + m[0].length);
    const top = Math.round(range.getClientRects()[0].top), last = lines[lines.length - 1];
    if (last && last.top === top) last.end = m.index + m[0].length;
    else lines.push({ top, start: m.index, end: m.index + m[0].length });
  }
  const out = { lines: lines.length, longest: Math.max(...lines.map(l => l.end - l.start)), columnPx: Math.round(p.getBoundingClientRect().width) };
  p.remove();
  return JSON.stringify(out);
})()
```

### Focus

Reload, press **Tab once** (a real key press, not `focus()`), then run this.
Pass: `active` is `skip-link` and the outline is `solid` and `2px`.

```js
(() => {
  const a = document.activeElement, cs = getComputedStyle(a);
  return JSON.stringify({ active: a.className, outline: [cs.outlineStyle, cs.outlineWidth, cs.outlineColor] });
})()
```

### Touch targets

At **360px**, pass: every appearance (Skin / Theme) button is at least 44 x 44.

```js
JSON.stringify([...document.querySelectorAll('.skinswitch .switchbtn')].map(b => {
  const r = b.getBoundingClientRect();
  return b.textContent + ' ' + Math.round(r.width) + 'x' + Math.round(r.height);
}))
```

### 4. Report

Quote each snippet's output in the PR, with the viewport and
`document.body.className` it was run under. Say which cells of the matrix you
did not run.

### 5. Tear down

```sh
sh scripts/testenv.sh --down
```

This removes the board container, its `retrobb_<ns>` and install databases, its
config and `storage/test.env`, and refuses anything that is not a test database. Run it
from the same worktree that started the board.
