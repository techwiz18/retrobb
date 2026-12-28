#!/usr/bin/env python3
"""Test SQL helpers refuse unsafe database names before running SQL (#314).

Static/offline: no board needed, but the suite is discovered by the gate.
"""
import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import ROOT, db_name, sql

for name in ('retrobb_test', 'retrobb_0', 'retrobb_install_check_sub'):
    try:
        check('valid name accepted: ' + name, db_name(name) == name)
    except Exception as e:
        check('valid name accepted: ' + name, False, e)

for name in ('', 'retrobb', 'retrobb_', 'retrobb_live`', 'retrobb_x`; DROP DATABASE retrobb_live',
             'other_db', 'retrobb_x y', 'retrobb_test\n', 'retrobb-1'):
    try:
        db_name(name)
        ok = False
    except ValueError:
        ok = True
    check('unsafe name rejected: %r' % (name,), ok)

try:
    sql('SELECT 1', db='retrobb_x`; DROP DATABASE retrobb_live')
    rejected = False
except ValueError:
    rejected = True
check('_webtest.sql rejects an unsafe db before running SQL', rejected)

env = dict(os.environ, RETROBB_INSTALL_DB='retrobb_install_x`')
r = subprocess.run([sys.executable, 'scripts/subfoldercheck.py'], cwd=ROOT,
                   env=env, capture_output=True, text=True)
check('subfoldercheck rejects an unsafe install db before running SQL',
      r.returncode != 0 and 'unsafe database name' in (r.stderr + r.stdout),
      (r.stderr + r.stdout)[-200:])

finish()
