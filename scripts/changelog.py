#!/usr/bin/env python3
"""Changelog fragments: one file per change, merged into CHANGELOG.md at release.

Every ticket used to add a bullet at the top of `## [Unreleased]`, so any two
open PRs conflicted (GitHub ignores the `merge=union` attribute, and each
conflict meant an update and a full gate re-run). A ticket now adds its own
file instead, which cannot conflict:

    changelog.d/<issue>-<slug>.<category>.md      e.g. 234-board-tagline.added.md

<category> is one of CATEGORIES (the `### ` headings). The file holds one or
more bullets exactly as they would appear in CHANGELOG.md (`- text`, with
indented continuation lines). Cutting a release assembles them:

    python3 scripts/changelog.py check       # validate the fragments (hygienecheck runs it)
    python3 scripts/changelog.py assemble    # fold them into [Unreleased], delete the files

`internal` fragments are assembled into DEVELOPER_CHANGELOG.md; every other
category goes into CHANGELOG.md (the admin changelog). Fragments sit above the
bullets already under each heading, newest issue first.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAGMENT_DIR = os.path.join(ROOT, 'changelog.d')
CHANGELOG = os.path.join(ROOT, 'CHANGELOG.md')
DEVELOPER_CHANGELOG = os.path.join(ROOT, 'DEVELOPER_CHANGELOG.md')
# Canonical order of the `### ` headings inside a section.
CATEGORIES = ['added', 'changed', 'fixed', 'security', 'removed', 'internal', 'upgrading']
NAME_RE = re.compile(r'^(\d+)-([a-z0-9-]+)\.(%s)\.md$' % '|'.join(CATEGORIES))


def target_file(name):
    """internal fragments go to the developer changelog; everything else to the admin one."""
    m = NAME_RE.match(name)
    return DEVELOPER_CHANGELOG if m and m.group(3) == 'internal' else CHANGELOG


def split_fragments(fragments):
    """{changelog path: [(name, text)]} for assemble."""
    out = {CHANGELOG: [], DEVELOPER_CHANGELOG: []}
    for name, text in fragments:
        out[target_file(name)].append((name, text))
    return out


def list_fragments(directory=None):
    """[(filename, text)] for every file under changelog.d except README.md."""
    directory = FRAGMENT_DIR if directory is None else directory
    if not os.path.isdir(directory):
        return []
    out = []
    for name in sorted(os.listdir(directory)):
        if name == 'README.md' or name.startswith('.'):
            continue
        with open(os.path.join(directory, name), encoding='utf-8') as fh:
            out.append((name, fh.read()))
    return out


def problems(fragments):
    """Human-readable problems with a [(name, text)] list; empty when clean."""
    found = []
    seen = {}
    for name, text in fragments:
        if not NAME_RE.match(name):
            found.append('%s: name must be <issue>-<slug>.<%s>.md' % (name, '|'.join(CATEGORIES)))
            continue
        lines = text.rstrip('\n').split('\n')
        if not text.strip() or not lines[0].startswith('- '):
            found.append('%s: must start with a "- " bullet' % name)
        elif any(ln.startswith('#') for ln in lines):
            found.append('%s: no headings; the category comes from the file name' % name)
        elif any(ln.strip() and not (ln.startswith('- ') or ln[0] in ' \t') for ln in lines):
            found.append('%s: continuation lines must be indented' % name)
        for bullet in re.findall(r'(?m)^- .*(?:\n[ \t]+\S.*)*', text):
            key = ' '.join(bullet.split())
            if key in seen:
                found.append('%s: same bullet as %s' % (name, seen[key]))
            seen[key] = name
    return found


def assemble_text(changelog, fragments):
    """CHANGELOG text with the fragments folded into the top [Unreleased]."""
    head = re.search(r'(?m)^## \[Unreleased\][^\n]*\n', changelog)
    if not head:
        raise ValueError('CHANGELOG has no [Unreleased] section')
    nxt = re.search(r'(?m)^## ', changelog[head.end():])
    end = head.end() + nxt.start() if nxt else len(changelog)
    body = changelog[head.end():end]

    # {category: [bullet text]} from the fragments, newest issue first.
    new = {}
    ordered = sorted(fragments, key=lambda f: -int(NAME_RE.match(f[0]).group(1)))
    for name, text in ordered:
        new.setdefault(NAME_RE.match(name).group(3), []).append(text.rstrip('\n'))

    # Split the existing body into (heading line, bullets) blocks.
    parts = re.split(r'(?m)^(### .*)\n', body)
    preamble, blocks = parts[0], list(zip(parts[1::2], parts[2::2]))
    by_cat = {}
    extra = []
    for heading, text in blocks:
        cat = heading[4:].strip().split()[0].lower() if heading[4:].strip() else ''
        if cat in CATEGORIES and cat not in by_cat:
            by_cat[cat] = (heading, text)
        else:
            extra.append((heading, text))
    for cat, bullets in new.items():
        heading, text = by_cat.get(cat, ('### ' + cat.capitalize(), ''))
        by_cat[cat] = (heading, '\n'.join(bullets) + '\n' + text.lstrip('\n'))
    ordered_blocks = [by_cat[c] for c in CATEGORIES if c in by_cat] + extra
    out = preamble
    for heading, text in ordered_blocks:
        out += heading + '\n' + text.rstrip('\n') + '\n'
    if nxt:
        out += '\n'
    return changelog[:head.end()] + out + changelog[end:]


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'check'
    frags = list_fragments()
    bad = problems(frags)
    if cmd == 'check':
        for line in bad:
            print('FAIL ' + line)
        print('%d fragment(s)%s' % (len(frags), '' if not bad else ', %d problem(s)' % len(bad)))
        return 1 if bad else 0
    if cmd == 'assemble':
        if bad:
            print('\n'.join('FAIL ' + b for b in bad), file=sys.stderr)
            return 1
        if not frags:
            print('no fragments to assemble')
            return 0
        for path, group in split_fragments(frags).items():
            if not group:
                continue
            with open(path, encoding='utf-8') as fh:
                text = fh.read()
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(assemble_text(text, group))
        for name, _ in frags:
            os.remove(os.path.join(FRAGMENT_DIR, name))
        print('assembled %d fragment(s) into [Unreleased]' % len(frags))
        return 0
    print('usage: changelog.py [check|assemble]', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
