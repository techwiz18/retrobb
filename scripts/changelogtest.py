#!/usr/bin/env python3
"""Changelog fragments (scripts/changelog.py): static, no board needed.

Pins the file-name and content rules, that assembling folds fragments into the
top [Unreleased] in canonical heading order without touching released
sections, and that the repository's own changelog.d/ is clean.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
import changelog as cl

BASE = '''# C

## [Unreleased]
### Fixed
- old fix
### Internal
- old internal

## [1.0.0] - x
### Added
- shipped
'''

good = [('12-alpha.added.md', '- a one\n  more\n'),
        ('30-beta.fixed.md', '- b fix\n'),
        ('7-gamma.added.md', '- g add\n')]
check('clean fragments pass', not cl.problems(good), cl.problems(good))

for label, frag in [
        ('a name without an issue number fails', ('alpha.added.md', '- x\n')),
        ('an unknown category fails', ('1-a.bogus.md', '- x\n')),
        ('a fragment not starting with a bullet fails', ('1-a.added.md', 'x\n')),
        ('a heading inside a fragment fails', ('1-a.added.md', '- x\n### Fixed\n')),
        ('an unindented continuation line fails', ('1-a.added.md', '- x\nmore\n')),
        ('an empty fragment fails', ('1-a.added.md', '\n'))]:
    check(label, bool(cl.problems([frag])))
check('the same bullet in two fragments fails',
      bool(cl.problems([('1-a.added.md', '- x\n'), ('2-b.fixed.md', '- x\n')])))

out = cl.assemble_text(BASE, good)
unrel, released = out.split('## [1.0.0]')
check('assembling creates headings in canonical order',
      unrel.index('### Added') < unrel.index('### Fixed') < unrel.index('### Internal'))
check('newest issue first within a heading',
      unrel.index('- b fix') < unrel.index('- old fix') and unrel.index('- a one') < unrel.index('- g add'))
check('existing bullets are kept under their heading',
      unrel.index('### Internal') < unrel.index('- old internal'))
check('multi-line bullets stay whole', '- a one\n  more\n' in unrel)
check('released sections are untouched', released.startswith(' - x\n### Added\n- shipped'))
check('assembling nothing changes nothing', cl.assemble_text(BASE, []) == BASE)

frags = cl.list_fragments()
routed = cl.split_fragments(good + [('9-alpha.internal.md', '- dev change\n'),
                                    ('8-beta.fixed.md', '- admin fix\n')])
check('internal fragments route to the developer changelog',
      [n for n, _ in routed[cl.DEVELOPER_CHANGELOG]] == ['9-alpha.internal.md'])
check('other fragments route to the admin changelog',
      sorted(n for n, _ in routed[cl.CHANGELOG]) ==
      sorted(['12-alpha.added.md', '30-beta.fixed.md', '7-gamma.added.md', '8-beta.fixed.md']))

with tempfile.TemporaryDirectory() as tmp:
    admin_path = os.path.join(tmp, 'CHANGELOG.md')
    dev_path = os.path.join(tmp, 'DEVELOPER_CHANGELOG.md')
    frag_dir = os.path.join(tmp, 'changelog.d')
    os.makedirs(frag_dir)
    for path in (admin_path, dev_path):
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('# C\n\n## [Unreleased]\n')
    for name, text in [('12-alpha.added.md', '- admin change\n'), ('9-beta.internal.md', '- dev change\n')]:
        with open(os.path.join(frag_dir, name), 'w', encoding='utf-8') as fh:
            fh.write(text)
    saved = cl.CHANGELOG, cl.DEVELOPER_CHANGELOG, cl.FRAGMENT_DIR
    cl.CHANGELOG, cl.DEVELOPER_CHANGELOG, cl.FRAGMENT_DIR = admin_path, dev_path, frag_dir
    try:
        rc = cl.main(['changelog.py', 'assemble'])
    finally:
        cl.CHANGELOG, cl.DEVELOPER_CHANGELOG, cl.FRAGMENT_DIR = saved
    with open(admin_path, encoding='utf-8') as fh:
        admin_text = fh.read()
    with open(dev_path, encoding='utf-8') as fh:
        dev_text = fh.read()
    check('assemble writes admin fragments to the admin changelog',
          rc == 0 and 'admin change' in admin_text and 'dev change' not in admin_text)
    check('assemble writes internal fragments to the developer changelog',
          'dev change' in dev_text and 'admin change' not in dev_text)
    check('assemble deletes the assembled fragments', not os.listdir(frag_dir))

check('the repository fragments are clean', not cl.problems(frags), cl.problems(frags))
finish()
