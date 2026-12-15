"""A MyISAM board upgrades: foreign-key parents are converted to InnoDB.

Some hosts (live 1.0.0 incident, MariaDB on cPanel) default to MyISAM, so the
core tables of an older board are MyISAM. Migration 020 creates an InnoDB table
with a foreign key to users; InnoDB cannot reference MyISAM (errno 150) and the
migrator died there, leaving 021-028 unapplied and every forum unreadable.

Self-contained: builds a scratch database whose pre-020 schema is MyISAM, runs
the current migrator, and asserts it completes, converts only the referenced
parents, and keeps every row. The scratch database and config are removed.
"""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test') + '_myisam'
SRC = os.path.join(ROOT, 'storage', 'test-config.php')
CFG = os.path.join(tempfile.mkdtemp(prefix='enginetest'), 'config.php')


def mysql(sql, db='', stdin=None, force=False):
    cmd = ['docker', 'exec', '-i', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-N', '-B']
    if force:
        cmd.append('--force')
    cmd += ([db] if db else []) + (['-e', sql] if sql else [])
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True)


def migrate():
    return subprocess.run(
        ['docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php',
         '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php', 'bin/migrate.php'],
        capture_output=True, text=True)


def engines():
    out = mysql("SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA='%s'" % DB).stdout
    return dict(line.split('\t') for line in out.splitlines() if '\t' in line)


try:
    cfg = open(SRC).read()
    old = [line for line in cfg.splitlines() if "'mysql_db'" in line][0]
    open(CFG, 'w').write(cfg.replace(old, "    'mysql_db' => '%s'," % DB))
    mysql("DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci; "
          "GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES" % (DB, DB, DB))
    old_files = sorted(f for f in os.listdir(os.path.join(ROOT, 'migrations')) if f < '020')
    script = 'SET default_storage_engine=MyISAM;\n' + '\n'.join(
        open(os.path.join(ROOT, 'migrations', f)).read() for f in old_files)
    mysql('', DB, stdin=script, force=True)
    mysql("INSERT INTO users (username,email,password_hash,created_at) VALUES ('enginetest','e@example.test','x',NOW())", DB)
    before = engines()
    check('fixture: users is MyISAM', before.get('users') == 'MyISAM', str(before))

    r = migrate()
    check('migrator completes on a MyISAM board', r.returncode == 0 and 'Migrations done.' in r.stdout,
          (r.stdout + r.stderr)[-400:])
    after = engines()
    check('users converted to InnoDB', after.get('users') == 'InnoDB', str(after))
    check('forums converted to InnoDB', after.get('forums') == 'InnoDB', str(after))
    check('unreferenced tables left alone', after.get('posts') == 'MyISAM' and after.get('settings') == 'MyISAM', str(after))
    check('later migrations applied', 'remember_tokens' in after and 'forum_permissions' in after)
    check('rows survive the conversion',
          mysql("SELECT COUNT(*) FROM users WHERE username='enginetest'", DB).stdout.strip() == '1')
    check('second run is a no-op', migrate().returncode == 0)
finally:
    mysql('DROP DATABASE IF EXISTS `%s`' % DB)
    try:
        os.remove(CFG)
        os.rmdir(os.path.dirname(CFG))
    except OSError:
        pass
finish()
