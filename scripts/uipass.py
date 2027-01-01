"""Automated UI pass (docs/ops/ui-pass.md).

Drives Chromium across the documented viewport, theme and skin matrix against
the gate's disposable board and checks the observable layout properties:
horizontal overflow, smallest rendered text, post line length, keyboard focus
and touch targets. The manual snippets and instructions stay in
docs/ops/ui-pass.md for diagnosing a failure by hand.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish, note
from _webtest import BASE

TOPIC = '/topic/welcome-to-retrobb-read-this-first.t1'
WIDTHS = (1280, 760, 360)
THEMES = ('light', 'dark')
SKINS = ('classic', 'midnight')

OVERFLOW_JS = """() => {
  const name = e => e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : '');
  return {
    px: document.documentElement.scrollWidth - innerWidth,
    wide: [...document.querySelectorAll('body *')]
      .filter(e => e.getBoundingClientRect().right > innerWidth + 0.5)
      .slice(0, 5).map(name),
  };
}"""

MIN_TEXT_JS = """() => {
  const name = e => e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : '');
  let min = { px: Infinity, el: null };
  for (const e of document.querySelectorAll('body *')) {
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) continue;
    const px = parseFloat(getComputedStyle(e).fontSize);
    if (px < min.px) min = { px, el: name(e) };
  }
  return min;
}"""

POST_LINE_JS = """() => {
  const p = document.createElement('p');
  p.textContent = 'The quick brown fox jumps over the lazy dog while the old modem screeches its way onto the board, and everybody agrees that a long paragraph of ordinary prose should wrap well before it reaches the far edge of the post body at any width. '.repeat(4);
  const col = document.querySelector('.postright');
  if (!col) return { lines: 0, longest: 999, columnPx: 0 };
  col.appendChild(p);
  const node = p.firstChild, range = document.createRange(), lines = [];
  for (const m of node.data.matchAll(/\\S+/g)) {
    range.setStart(node, m.index); range.setEnd(node, m.index + m[0].length);
    const top = Math.round(range.getClientRects()[0].top), last = lines[lines.length - 1];
    if (last && last.top === top) last.end = m.index + m[0].length;
    else lines.push({ top, start: m.index, end: m.index + m[0].length });
  }
  const out = { lines: lines.length, longest: Math.max(...lines.map(l => l.end - l.start)), columnPx: Math.round(p.getBoundingClientRect().width) };
  p.remove();
  return out;
}"""

FOCUS_JS = """() => {
  const a = document.activeElement, cs = getComputedStyle(a);
  return { active: a.className, outline: [cs.outlineStyle, cs.outlineWidth, cs.outlineColor] };
}"""

# True when leaving now would ask the visitor to confirm.
WARNS_JS = """() => {
  const ev = new Event('beforeunload', { cancelable: true });
  window.dispatchEvent(ev);
  return ev.defaultPrevented;
}"""

TOUCH_JS = """() => [...document.querySelectorAll('.skinswitch .switchbtn')].map(b => {
  const r = b.getBoundingClientRect();
  return { label: b.textContent.trim(), w: Math.round(r.width), h: Math.round(r.height) };
})"""


def sign_in(page):
    page.goto(BASE + '/login', wait_until='load')
    page.fill('input[name="login"]', 'admin')
    page.fill('input[name="password"]', 'admin123')
    page.click('form:has(input[name="password"]) button[type="submit"]')
    page.wait_for_load_state('load')


def compose_guard(page):
    """#348: leaving a composer with unsent changes asks first."""
    page.goto(BASE + TOPIC, wait_until='load')
    check('guard: untouched reply box does not warn', not page.evaluate(WARNS_JS))
    page.fill('#replybox-ta', 'half a thought')
    check('guard: typed reply warns', page.evaluate(WARNS_JS))
    forum = page.get_attribute('.breadcrumb a >> nth=-1', 'href')
    fid = forum.rsplit('.f', 1)[1]
    page.goto(BASE + '/new-topic/' + fid, wait_until='load')
    check('guard: untouched new topic does not warn', not page.evaluate(WARNS_JS))
    page.fill('input[name="title"]', 'a subject')
    check('guard: typed subject warns', page.evaluate(WARNS_JS))
    page.goto(BASE + '/post/1/edit', wait_until='load')
    check('guard: prefilled post edit does not warn', not page.evaluate(WARNS_JS))
    page.fill('textarea[name="body"]', 'rewritten')
    check('guard: edited post warns', page.evaluate(WARNS_JS))
    # Submitting sends the text, so leaving is fine from then on.
    page.eval_on_selector('textarea[name="body"]',
                          "t => t.form.addEventListener('submit', e => e.preventDefault())")
    page.click('textarea[name="body"] ~ button[type="submit"]')
    check('guard: submitting does not warn', not page.evaluate(WARNS_JS))


def quote_button(page):
    """#347: Quote inserts the post's BBCode source, not its rendered text."""
    page.goto(BASE + TOPIC, wait_until='load')
    page.eval_on_selector('.quotebtn', "b => b.dataset.quote = '[b]from source[/b]'")
    page.click('.quotebtn')
    value = page.input_value('#replybox-ta')
    check('quote: inserts the post source',
          value.startswith('[quote=') and '[b]from source[/b][/quote]' in value, value[:200])


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        note('SKIP Playwright not installed: python3 -m pip install playwright && python3 -m playwright install chromium')
        finish()
        return

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': WIDTHS[0], 'height': 900})
            page = context.new_page()
            for theme in THEMES:
                for skin in SKINS:
                    for width in WIDTHS:
                        tag = '%s/%s/%dpx' % (skin, theme, width)
                        context.clear_cookies()
                        context.add_cookies([
                            {'name': 'retrobb_skin', 'value': skin, 'url': BASE},
                            {'name': 'retrobb_theme', 'value': theme, 'url': BASE},
                        ])
                        page.set_viewport_size({'width': width, 'height': 900})
                        response = page.goto(BASE + TOPIC, wait_until='load')
                        if response is None or response.status != 200:
                            check('%s: topic page loads' % tag, False,
                                  response.status if response is not None else 'no response')
                            continue

                        body_class = page.evaluate('document.body.className')
                        check('%s: requested skin and theme apply' % tag,
                              ('skin-' + skin) in body_class and ('theme-' + theme) in body_class,
                              body_class)

                        overflow = page.evaluate(OVERFLOW_JS)
                        check('%s: no horizontal overflow' % tag,
                              overflow['px'] <= 0 and not overflow['wide'], overflow)

                        smallest = page.evaluate(MIN_TEXT_JS)
                        check('%s: smallest rendered text is at least 11px' % tag,
                              smallest['px'] >= 11, smallest)

                        postline = page.evaluate(POST_LINE_JS)
                        check('%s: post lines are at most 80 characters' % tag,
                              postline['lines'] > 0 and postline['longest'] <= 80, postline)

                        page.reload(wait_until='load')
                        page.keyboard.press('Tab')
                        focus = page.evaluate(FOCUS_JS)
                        check('%s: first Tab reaches the skip link with a 2px solid outline' % tag,
                              focus['active'] == 'skip-link'
                              and focus['outline'][0] == 'solid'
                              and focus['outline'][1] == '2px', focus)

                        if width == 360:
                            targets = page.evaluate(TOUCH_JS)
                            check('%s: skin/theme buttons are at least 44x44' % tag,
                                  bool(targets) and all(t['w'] >= 44 and t['h'] >= 44 for t in targets),
                                  targets)

            context.clear_cookies()
            sign_in(page)
            compose_guard(page)
            quote_button(page)
        finally:
            browser.close()
    finish()


if __name__ == '__main__':
    main()
