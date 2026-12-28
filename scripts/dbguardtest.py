#!/usr/bin/env python3
"""Test SQL helpers refuse unsafe database names before running SQL (#314).

Static/offline: no board needed, but the suite is discovered by the gate.
"""
import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import ROOT, safe_db_name, sql

for name in ('retrobb_test', 'retrobb_0', 'retrobb_install_check_sub'):
    try:
        got = safe_db_name(name)
        ok = got == name
    except ValueError as e:
        ok = False
        got = e
    check('valid name accepted: ' + name, ok, got)

for name in ('', 'retrobb', 'retrobb_', 'retrobb_live`', 'retrobb_x`; DROP DATABASE retrobb_live',
             'other_db', 'retrobb_x y', 'retrobb_test\n', 'retrobb-1'):
    try:
        safe_db_name(name)
        ok = False
    except ValueError:
        ok = True
    check('unsafe name rejected: %r' % (name,), ok)

for bad in ('retrobb_x`; DROP DATABASE retrobb_live', ''):
    try:
        sql('SELECT 1', db=bad)
        rejected = False
    except ValueError:
        rejected = True
    check('_webtest.sql rejects unsafe db %r before running SQL' % (bad,), rejected)

env = dict(os.environ, RETROBB_INSTALL_DB='retrobb_install_x`')
r = subprocess.run([sys.executable, 'scripts/subfoldercheck.py'], cwd=ROOT,
                   env=env, capture_output=True, text=True)
check('subfoldercheck rejects an unsafe install db before running SQL',
      r.returncode != 0 and 'unsafe database name' in (r.stderr + r.stdout),
      (r.stderr + r.stdout)[-200:])

finish()
