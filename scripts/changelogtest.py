#!/usr/bin/env python3
"""Changelog fragments (scripts/changelog.py): static, no board needed.

Pins the file-name and content rules, that assembling folds fragments into the
top [Unreleased] in canonical heading order without touching released
sections, and that the repository's own changelog.d/ is clean.
"""
import os
import sys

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
check('the repository fragments are clean', not cl.problems(frags), cl.problems(frags))
finish()
