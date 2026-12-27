"""One date/time display contract across the board (issue #205).

Past stamps under 30 days read relative; older stamps, future/deadline stamps
and stray values go through the shared exact-time renderer, and Joined facts
stay date-only. Every surface must emit that markup as HTML, never a raw
Y-m-d H:i:s database stamp.
"""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import csrf, get, login, post, session, sql

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
TAG = 'zz205' + str(int(time.time()))
PASSWORD = 'password123'

# #205 requires the exact <time datetime="...Z" data-local-time> markup
# contract, emitted by core/helpers.php local_time_html() and rewritten by
# public/assets/forum.js, so these locks are deliberate and mirror that emitter.
OLD = '2001-02-03 04:05:06'
OLD_INSTANT = '2001-02-03T04:05:06Z'
OLD_TEXT = 'Feb 3, 2001, 4:05 AM UTC'
OLD_TIME = '<time datetime="%s" data-local-time>%s</time>' % (OLD_INSTANT, OLD_TEXT)
OLD2 = '2001-02-04 05:06:07'
OLD2_INSTANT = '2001-02-04T05:06:07Z'
OLD2_TEXT = 'Feb 4, 2001, 5:06 AM UTC'
OLD2_TIME = '<time datetime="%s" data-local-time>%s</time>' % (OLD2_INSTANT, OLD2_TEXT)
JOINED_STAMP = '2020-05-06 07:08:09'
JOINED_TEXT = 'May 6, 2020'
RAW = re.compile(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')
TIME = re.compile(r'<time datetime="([^"]+)" data-local-time>([^<]+)</time>')


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0])
    except (ValueError, IndexError):
        return 0


def php(code):
    r = subprocess.run(['docker', 'exec', NAME, 'php', '-r',
                        'require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app"); ' + code],
                       capture_output=True, text=True)
    return r.stdout.strip()


_hash = []


def password_hash():
    if not _hash:
        _hash.append(php('echo password_hash_safe("%s");' % PASSWORD))
    return _hash[0]


def mkuser(name, created_at, pending=False):
    sql("INSERT INTO users (username,email,password_hash,user_group,email_verified,created_at%s) "
        "VALUES ('%s','%s@example.test','%s','member',1,'%s'%s)"
        % (',erasure_requested_at' if pending else '', name, name, password_hash(), created_at,
           ", NOW() - INTERVAL 3 DAY" if pending else ''))
    return num("SELECT id FROM users WHERE username='%s'" % name)


def stamp(seconds_ago):
    t = time.gmtime(time.time() - seconds_ago)
    instant = time.strftime('%Y-%m-%dT%H:%M:%SZ', t)
    text = '%s %d, %d, %d:%02d %s UTC' % (
        time.strftime('%b', t), t.tm_mday, t.tm_year,
        (t.tm_hour % 12) or 12, t.tm_min, 'AM' if t.tm_hour < 12 else 'PM')
    return time.strftime('%Y-%m-%d %H:%M:%S', t), instant, text


def time_html(instant, text):
    return '<time datetime="%s" data-local-time>%s</time>' % (instant, text)


admin = session()
login(admin, 'admin', 'admin123')
admin_id = num("SELECT id FROM users WHERE username='admin'")
forum = num("SELECT id FROM forums ORDER BY id LIMIT 1")
forum_slug = sql("SELECT slug FROM forums WHERE id=%d" % forum)
forum_path = '/forum/%s.f%d' % (forum_slug, forum)

orig_last = sql("SELECT IFNULL(last_topic_id, 0) FROM forums WHERE id=%d" % forum)
author_name = 'zz205a' + TAG
pending_name = 'zz205p' + TAG
banned_name = 'zz205b' + TAG
author_id = pending_id = banned_id = 0


def mk_topic(title, slug, created, last, body, edited=None, stray=False):
    sql("INSERT INTO topics (forum_id,user_id,title,slug,views,posts_count,created_at,last_post_at,last_post_user_id) "
        "VALUES (%d,%d,'%s','%s',0,%d,'%s','%s',%d)"
        % (forum, author_id, title, slug, 2 if stray else 1, created, last, author_id))
    tid = num("SELECT id FROM topics WHERE slug='%s'" % slug)
    sql("INSERT INTO posts (topic_id,user_id,body_bbcode,body_html,created_at,edited_at) "
        "VALUES (%d,%d,'%s','%s','%s',%s)"
        % (tid, author_id, body, body, created, "'%s'" % edited if edited else 'NULL'))
    pid = num("SELECT id FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % tid)
    if stray:
        sql("INSERT INTO posts (topic_id,user_id,body_bbcode,body_html,created_at) "
            "VALUES (%d,%d,'zz205body stray','stray post body','<i>NULL')" % (tid, author_id))
    return tid, pid


def page(op, path, label):
    code, _, html = get(op, path)
    check('%s renders' % label, code == 200, code)
    m = RAW.search(html)
    check('%s: no raw stored timestamp' % label, not m, m.group(0) if m else '')
    check('%s: markup is emitted as HTML, not escaped' % label, '&lt;time' not in html)
    return html


try:
    author_id = mkuser(author_name, JOINED_STAMP)
    pending_id = mkuser(pending_name, time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime()), pending=True)
    banned_id = mkuser(banned_name, JOINED_STAMP)
    author = session()
    login(author, author_name, PASSWORD)

    future_stamp, future_instant, _ = stamp(-3600)
    future_html = php('echo time_html("%s");' % future_stamp)
    check('future stamp uses exact <time>, never relative',
          ('<time datetime="%s" data-local-time>' % future_instant) in future_html
          and 'just now' not in future_html and 'ago' not in future_html,
          future_html)
    check('empty timestamp renders nothing', php('echo time_html("");') == '')
    check('empty date-only timestamp renders nothing', php('echo date_only_html("");') == '')
    check('stray timestamp is not echoed', php('echo time_html("<i>NULL");') == '')

    recent_stamp, _, _ = stamp(3 * 3600 + 60)
    edited_recent, _, _ = stamp(2 * 3600 + 60)
    cred_stamp, _, _ = stamp(2 * 86400 + 60)
    old_tid, old_pid = mk_topic('zz205 old %s' % TAG, 'zz205-old-%s' % TAG, OLD, OLD,
                                'zz205body old', edited=OLD2, stray=True)
    recent_tid, _ = mk_topic('zz205 recent %s' % TAG, 'zz205-recent-%s' % TAG,
                             recent_stamp, recent_stamp, 'zz205body recent', edited=edited_recent)
    t29_stamp, _, _ = stamp(29 * 86400 + 60)
    t29_tid, _ = mk_topic('zz205 29d %s' % TAG, 'zz205-29d-%s' % TAG, t29_stamp, t29_stamp, 'zz205body 29d')
    t30_stamp, t30_instant, t30_text = stamp(30 * 86400 + 60)
    t30_tid, _ = mk_topic('zz205 30d %s' % TAG, 'zz205-30d-%s' % TAG, t30_stamp, t30_stamp, 'zz205body 30d')
    t30_time = time_html(t30_instant, t30_text)

    sql("UPDATE forums SET last_topic_id=%d WHERE id=%d" % (old_tid, forum))

    sql("INSERT INTO warnings (user_id,warned_by,reason,created_at) VALUES (%d,%d,'zz205 warning %s','%s')"
        % (author_id, admin_id, TAG, OLD))
    sql("INSERT INTO notifications (user_id,actor_id,type,topic_id,post_id,detail,created_at) "
        "VALUES (%d,%d,'warning',0,0,'zz205 alert %s','%s')" % (author_id, admin_id, TAG, OLD))
    sql("INSERT INTO modlog (actor_id,action,target_type,target_id,detail,created_at) "
        "VALUES (%d,'warn','user',%d,'zz205 modlog %s','%s')" % (admin_id, author_id, TAG, OLD))
    sql("INSERT INTO reports (post_id,topic_id,reporter_id,reason,status,created_at) "
        "VALUES (%d,%d,%d,'zz205 report %s','open','%s')" % (old_pid, old_tid, author_id, TAG, OLD))
    sql("INSERT INTO bans (user_id,banned_by,reason,expires_at,created_at) "
        "VALUES (%d,%d,'zz205 ban %s','%s','%s')" % (banned_id, admin_id, TAG, OLD2, OLD))

    sql("INSERT INTO mfa_credentials (user_id,factor_type,label,created_at,last_used_at) "
        "VALUES (%d,'totp','zz205 totp %s','%s','%s')" % (author_id, TAG, cred_stamp, OLD))
    sql("INSERT INTO mfa_credentials (user_id,factor_type,label,credential_id,created_at) "
        "VALUES (%d,'passkey','zz205 passkey %s','zz205-%s','%s')" % (author_id, TAG, TAG, OLD))

    sql("INSERT INTO pms (sender_id,recipient_id,subject,body_bbcode,body_html,created_at) "
        "VALUES (%d,%d,'zz205 pm old %s','x','x','%s')" % (admin_id, author_id, TAG, OLD))
    pm_id = num("SELECT id FROM pms WHERE subject='zz205 pm old %s'" % TAG)
    sql("INSERT INTO pms (sender_id,recipient_id,subject,body_bbcode,body_html,created_at,sender_deleted,recipient_deleted) "
        "VALUES (%d,%d,'zz205 pm trash %s','x','x','%s',1,1)" % (admin_id, author_id, TAG, OLD))
    sql("INSERT INTO pms (sender_id,recipient_id,subject,body_bbcode,body_html,created_at,reply_to_id) "
        "VALUES (%d,%d,'Re: zz205 pm old %s','x','x','%s',%d)" % (author_id, admin_id, TAG, OLD, pm_id))
    sql("INSERT INTO pm_drafts (user_id,to_name,subject,body_bbcode,created_at,updated_at) "
        "VALUES (%d,'admin','zz205 draft %s','x','%s','%s')" % (author_id, TAG, OLD, OLD))

    # --- topic page: one header timestamp, edited marker, Joined, stray value ---
    topic = page(admin, '/topic/zz205-old-%s.t%d' % (TAG, old_tid), 'old topic')
    check('old post header shows exactly one exact timestamp',
          re.findall(r'<span class="postdate">(.*?)</span>', topic) == [OLD_TIME, ''],
          re.findall(r'<span class="postdate">(.*?)</span>', topic))
    check('old post edited marker uses the exact renderer',
          ('<div class="editedmark">Edited %s</div>' % OLD2_TIME) in topic)
    check('stray post timestamp is not echoed raw', '<i>NULL' not in topic)
    check('post author Joined is date-only', 'Joined %s' % JOINED_TEXT in topic and JOINED_STAMP not in topic)
    check('old topic renders the exact time markup', OLD_TIME in topic)
    check('old topic drops the old raw stamp', OLD not in topic and OLD2 not in topic)

    recent = page(admin, '/topic/zz205-recent-%s.t%d' % (TAG, recent_tid), 'recent topic')
    check('recent post header is relative with no <time> wrapper',
          re.findall(r'<span class="postdate">(.*?)</span>', recent) == ['3 hr ago']
          and '<time' not in re.search(r'<span class="postdate">(.*?)</span>', recent).group(1))
    check('recent edited marker is relative',
          '<div class="editedmark">Edited 2 hr ago</div>' in recent)
    check('recent post author Joined is date-only', 'Joined %s' % JOINED_TEXT in recent)

    # --- threshold: 29 days relative, 30 days exact ---------------------------
    t29 = page(admin, '/topic/zz205-29d-%s.t%d' % (TAG, t29_tid), '29-day topic')
    h29 = re.search(r'<span class="postdate">(.*?)</span>', t29).group(1)
    check('29-day-old stamp is relative', h29 == '29 days ago', h29)
    t30 = page(admin, '/topic/zz205-30d-%s.t%d' % (TAG, t30_tid), '30-day topic')
    h30 = re.search(r'<span class="postdate">(.*?)</span>', t30).group(1)
    check('30-day-old stamp is exact <time> markup', h30 == t30_time, h30)

    # --- lists: board index, topic list, search, split page -------------------
    index_html = page(admin, '/', 'board index')
    check('board index last-post uses the exact markup', OLD_TIME in index_html and OLD not in index_html)

    forum_html = page(admin, forum_path, 'topic list')
    check('topic list old last-post is exact', OLD_TIME in forum_html)
    check('topic list recent last-post is relative', '3 hr ago' in forum_html)
    check('topic list 29-day last-post is relative', '29 days ago' in forum_html)
    check('topic list 30-day last-post is exact', t30_time in forum_html)

    search_html = page(admin, '/search?q=' + TAG, 'search')
    check('search results use the shared rules',
          OLD_TIME in search_html and '3 hr ago' in search_html and t30_time in search_html)

    split_html = page(admin, '/topic/%d/split' % old_tid, 'split page')
    check('split page old post uses the exact markup', OLD_TIME in split_html and OLD not in split_html)

    # --- profile: Joined date-only, recent post, warning, ban notice ----------
    profile = page(admin, '/members/%s.u%d' % (author_name, author_id), 'profile')
    m = re.search(r'<span class="num">([^<]+)</span><span class="lbl">Joined</span>', profile)
    check('profile Joined is M j, Y with no time', bool(m) and m.group(1) == JOINED_TEXT,
          m.group(1) if m else None)
    check('profile recent post uses the exact markup', OLD_TIME in profile and OLD not in profile)
    check('profile warning uses the exact markup', OLD_TIME in profile)

    # --- alerts, reports, modlog, erasures, AdminCP/ModCP bans, security --------
    alerts = page(author, '/alerts', 'alerts')
    check('alerts use the exact markup', OLD_TIME in alerts and OLD not in alerts)

    reports = page(admin, '/mod/reports', 'report queue')
    check('report queue uses the exact markup', OLD_TIME in reports and OLD not in reports)

    modlog = page(admin, '/admin/modlog', 'admin modlog')
    check('modlog uses the exact markup', OLD_TIME in modlog and OLD not in modlog)

    erasures = page(admin, '/admin/erasures', 'admin erasures')
    row = next((block for block in erasures.split('<div class="recent-row"') if pending_name in block), '')
    check('erasure request asked time is relative', 'asked 3 days ago' in row, row[:240])
    check('erasure due date is an exact future <time>',
          bool(TIME.search(row)) and '11 days' not in row, row[:240])
    requested = sql("SELECT erasure_requested_at FROM users WHERE id=%d" % pending_id)
    check('erasure row does not echo its raw stamp', bool(requested) and requested not in erasures)

    admin_bans = page(admin, '/admin/bans', 'AdminCP bans')
    check('AdminCP bans use the exact markup', OLD2_TIME in admin_bans and OLD2 not in admin_bans)
    mod_bans = page(admin, '/mod/bans', 'ModCP bans')
    check('ModCP ban span uses the exact renderer',
          ('1d ban from ' + OLD_TIME) in mod_bans and OLD not in mod_bans)

    admin_security = page(admin, '/admin/security?filter=enrolled', 'AdminCP security')
    check('AdminCP security last-used uses the exact markup', OLD_TIME in admin_security)

    # --- signed-out erasure notice (future due date) ---------------------------
    pending_op = session()
    _, _, lf = get(pending_op, '/login')
    final_url, _ = post(pending_op, '/login', {'csrf': csrf(lf), 'login': pending_name, 'password': PASSWORD})
    check('pending member lands on the erasure notice', final_url.endswith('/login/erasure'), final_url)
    pending_html = page(pending_op, '/login/erasure', 'signed-out erasure notice')
    due = TIME.search(pending_html)
    check('erasure notice shows the due time as exact <time>', due is not None,
          pending_html[:240])
    check('erasure notice never shows the due time relative',
          due is not None and 'days' not in pending_html and 'soon after' in pending_html)

    # --- PMs and drafts ---------------------------------------------------------
    inbox = page(author, '/pm', 'PM inbox')
    check('PM inbox uses the exact markup', OLD_TIME in inbox and OLD not in inbox)
    sent = page(admin, '/pm/sent', 'PM sent')
    check('PM sent uses the exact markup', OLD_TIME in sent and OLD not in sent)
    trash = page(admin, '/pm/trash', 'PM trash')
    check('PM trash uses the exact markup', OLD_TIME in trash and OLD not in trash)
    drafts = page(author, '/pm/drafts', 'PM drafts')
    check('PM drafts use the exact markup', OLD_TIME in drafts and OLD not in drafts)
    pm_show = page(author, '/pm/%d' % pm_id, 'PM show')
    check('PM show uses the exact markup', OLD_TIME in pm_show and OLD not in pm_show)

    security = page(author, '/settings/security', 'settings security')
    check('credential added time is relative', 'added 2 days ago' in security)
    check('credential last-used uses the exact markup', OLD_TIME in security and OLD not in security)
    check('passkey created time uses the exact markup', OLD_TIME in security)

finally:
    sql("DELETE FROM posts WHERE body_bbcode LIKE 'zz205body%'")
    sql("DELETE FROM topics WHERE slug LIKE 'zz205-%'")
    sql("DELETE FROM warnings WHERE reason LIKE 'zz205 %'")
    sql("DELETE FROM notifications WHERE detail LIKE 'zz205 %'")
    sql("DELETE FROM modlog WHERE detail LIKE 'zz205 %'")
    sql("DELETE FROM reports WHERE reason LIKE 'zz205 %'")
    sql("DELETE FROM bans WHERE reason LIKE 'zz205 %'")
    sql("DELETE FROM pms WHERE subject LIKE 'zz205 %' OR subject LIKE 'Re: zz205 %'")
    sql("DELETE FROM pm_drafts WHERE subject LIKE 'zz205 %'")
    for uid in (author_id, pending_id, banned_id):
        if uid:
            sql("DELETE FROM mfa_credentials WHERE user_id=%d" % uid)
            sql("DELETE FROM users WHERE id=%d" % uid)
    sql("UPDATE forums SET last_topic_id=%s WHERE id=%d"
        % (orig_last if orig_last and orig_last != '0' else 'NULL', forum))

finish()
