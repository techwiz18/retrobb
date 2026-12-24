"""On MariaDB the migrator must not turn column defaults into text.

MariaDB reports a column default as an SQL expression (NULL, 'open'), MySQL as
the bare value. The latin1 -> utf8mb4 healing quoted whatever it read, so on a
MariaDB board every healed nullable column defaulted to the TEXT 'NULL' and
every string default gained literal quote marks. The live symptom: a unique
mfa_credentials.credential_id defaulting to 'NULL' lets one authenticator on
the whole board enrol, and the second answers 500 (duplicate entry 'NULL').

Only a real MariaDB shows this, so the suite starts its own throwaway server.
The reference is the same schema built on utf8mb4, which is never healed.
"""
import os, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = os.environ.get('RETROBB_TEST_DB', 'retrobb_test').replace('_', '-') + '-mariadb'
TMP = tempfile.mkdtemp(prefix='mariadbdefaults')
CFG = os.path.join(TMP, 'config.php')

ENROL = r'''
require "core/Bootstrap.php";
\RetroBB\Core\Bootstrap::cli(getcwd());
$ids = \RetroBB\Core\Db::pdo()->query(
    "SELECT id FROM users WHERE username IN ('admin','dialup_dan') ORDER BY id")->fetchAll(PDO::FETCH_COLUMN);
foreach ($ids as $id) {
    try {
        $codes = \RetroBB\Models\Mfa::activateTotp((int) $id, "Phone", "envelope", 1);
        echo count($codes) === 10 ? "ok " : "nocodes ";
    } catch (Throwable $t) {
        echo $t->getMessage(), " ";
    }
}
'''


def db(query, name=''):
    r = subprocess.run(['docker', 'exec', NAME, 'mariadb', '-h127.0.0.1', '-uroot', '-proot', '-N', '-B']
                       + ([name] if name else []) + ['-e', query], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else 'ERROR ' + r.stderr.strip()


def php(name, *args):
    with open(CFG, 'w') as fh:
        fh.write("<?php return ['mysql_host'=>'%s','mysql_port'=>3306,'mysql_db'=>'%s',"
                 "'mysql_user'=>'root','mysql_pass'=>'root'];" % (NAME, name))
    r = subprocess.run(['docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php',
                        '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php'] + list(args),
                       capture_output=True, text=True)
    return r.stdout + r.stderr


def defaults(name):
    rows = db("SELECT CONCAT(TABLE_NAME,'.',COLUMN_NAME), COALESCE(COLUMN_DEFAULT,'(none)') "
              "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='%s'" % name).splitlines()
    return dict(line.split('\t', 1) for line in rows if '\t' in line)


def drift(name):
    """Columns whose default differs from the never-healed reference schema."""
    got = defaults(name)
    return sorted(k for k in REF if got.get(k) != REF[k])


try:
    subprocess.run(['docker', 'rm', '-f', NAME], capture_output=True)
    subprocess.run(['docker', 'run', '-d', '--rm', '--name', NAME, '--network', 'retrobb-net',
                    '--tmpfs', '/var/lib/mysql', '-e', 'MARIADB_ROOT_PASSWORD=root', 'mariadb:10.11'],
                   capture_output=True, check=True)
    for _ in range(90):
        if db('SELECT 1') == '1':
            break
        time.sleep(1)
    db('CREATE DATABASE ref CHARACTER SET utf8mb4; CREATE DATABASE healed CHARACTER SET latin1')

    php('ref', 'bin/migrate.php')
    REF = defaults('ref')
    check('reference schema built', len(REF) > 100, len(REF))

    out = php('healed', 'bin/migrate.php', '--seed')
    check('latin1 board was healed', 'Converting mfa_credentials.credential_id' in out, out[-300:])
    bad = drift('healed')
    check('healing keeps every column default', bad == [], bad)
    res = php('healed', '-r', ENROL).split()
    check('two members can each enrol an authenticator', res == ['ok', 'ok'], ' '.join(res))

    # A board an earlier migrator already damaged: the defaults it wrote and
    # the rows those defaults produced. Real values must survive the repair.
    db("""DELETE FROM mfa_credentials; DELETE FROM mfa_recovery_codes;
        ALTER TABLE mfa_credentials ALTER credential_id SET DEFAULT 'NULL', ALTER last_used_at SET DEFAULT 'NULL',
          ALTER label SET DEFAULT '\\'\\'';
        ALTER TABLE posts ALTER deleted_at SET DEFAULT 'NULL';
        ALTER TABLE reports ALTER status SET DEFAULT '\\'open\\'';
        INSERT INTO mfa_credentials (user_id, factor_type, created_at) SELECT id, 'totp', 'x' FROM users WHERE username='admin';
        INSERT INTO mfa_credentials (user_id, factor_type, credential_id, label, created_at, last_used_at)
          SELECT id, 'passkey', 'real-id', 'Key', 'x', '2026-01-01 00:00:00' FROM users WHERE username='admin';
        UPDATE posts SET deleted_at='NULL' WHERE id=1;
        UPDATE posts SET deleted_at='2026-01-01 00:00:00' WHERE id=2""", 'healed')
    check('fixture: the damaged default is stored as text',
          db("SELECT credential_id='NULL' FROM mfa_credentials WHERE factor_type='totp'", 'healed') == '1'
          and len(drift('healed')) == 5, drift('healed'))

    php('healed', 'bin/migrate.php')
    bad = drift('healed')
    check('migrating repairs damaged defaults', bad == [], bad)
    check('rows holding the text are repaired',
          db("SELECT credential_id IS NULL, last_used_at IS NULL, label='' FROM mfa_credentials"
             " WHERE factor_type='totp'", 'healed') == '1\t1\t1'
          and db('SELECT deleted_at IS NULL FROM posts WHERE id=1', 'healed') == '1')
    check('real values are untouched',
          db("SELECT credential_id, label, last_used_at FROM mfa_credentials WHERE factor_type='passkey'", 'healed')
          == 'real-id\tKey\t2026-01-01 00:00:00'
          and db('SELECT deleted_at FROM posts WHERE id=2', 'healed') == '2026-01-01 00:00:00')
    res = php('healed', '-r', ENROL).split()
    check('repaired board: both members can enrol', res == ['ok', 'ok'], ' '.join(res))
    check('a further run changes nothing', 'Repaired default' not in php('healed', 'bin/migrate.php'))
finally:
    subprocess.run(['docker', 'rm', '-f', NAME], capture_output=True)
    if os.path.exists(CFG):
        os.remove(CFG)
    os.rmdir(TMP)
finish()
