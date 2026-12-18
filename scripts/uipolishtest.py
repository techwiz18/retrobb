"""UI polish pins (#183): pressed buttons must not change box height, a hidden
emoji grid must stay hidden, every composer carries the BBCode buttons, the
masthead has no decorative window buttons, and the mod queue link shows a
badge while reports are open."""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, login, sql

admin = session()
login(admin, 'admin', 'admin123')

_, _, css = get(admin, '/assets/style-retro.css')
active = re.search(r'\.btn:active, \.smallbtn:active \{([^}]*)\}', css)
check('pressed buttons do not change padding (page would jump)',
      bool(active) and 'padding' not in active.group(1), active and active.group(1))
check('hidden emoji grids stay hidden (author display:grid beats [hidden])',
      '.emoji-grid[hidden] { display:none; }' in css)
check('window buttons CSS is gone', 'winbtns' not in css)

BB = ['data-bb="[b][/b]"', 'data-bb="[i][/i]"', 'data-bb="[url][/url]"',
      'data-bb="[quote][/quote]"', 'data-bb="[code][/code]"', 'aria-label="Insert emoji"']
fid = sql("SELECT id FROM forums ORDER BY id LIMIT 1")
for path in ('/pm/draft/new', '/new-topic/' + fid):
    code, _, page = get(admin, path)
    check('%s composer has the BBCode buttons and emoji picker' % path,
          code == 200 and all(b in page for b in BB), (code, [b for b in BB if b not in page]))
code, _, page = get(admin, '/pm/new')
check('DM composer has the BBCode buttons and emoji picker',
      code == 200 and all(b in page for b in BB), code)
check('masthead has no decorative window buttons', 'winbtns' not in page)

fixture = sql("SELECT CONCAT(p.id,'|',p.topic_id) FROM posts p JOIN topics t ON t.id=p.topic_id "
              "WHERE p.deleted=0 AND t.deleted=0 ORDER BY p.id LIMIT 1")
fpid, _, ftid = fixture.partition('|')
rid = int(sql("SELECT id FROM users WHERE username='dialup_dan'") or 0)
try:
    sql("DELETE FROM reports WHERE reason='uipolishtest fixture'")
    if fpid and ftid and rid:
        sql("INSERT INTO reports (post_id, topic_id, reporter_id, reason, status, created_at) "
            "VALUES (%s, %s, %d, 'uipolishtest fixture', 'open', NOW())" % (fpid, ftid, rid))
        _, _, page = get(admin, '/mod/reports')
        m = re.search(r'class="queuebadge"[^>]*>(\d+)<', page)
        check('mod queue link shows a badge for an open report', bool(m) and int(m.group(1)) >= 1, m and m.group(1))
        sql("DELETE FROM reports WHERE reason='uipolishtest fixture'")
        _, _, page = get(admin, '/mod/reports')
        m2 = re.search(r'class="queuebadge"[^>]*>(\d+)<', page)
        check('badge count drops when the report is removed',
              bool(m) and (m2 is None or int(m2.group(1)) == int(m.group(1)) - 1), (m and m.group(1), m2 and m2.group(1)))
finally:
    sql("DELETE FROM reports WHERE reason='uipolishtest fixture'")
finish()
