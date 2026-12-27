#!/usr/bin/env python3
"""Offline tests for scripts/release-detector.py (spec #14, ticket #18).

Stubs `gh` on PATH with canned GitHub Releases API JSON and drives the
detector through its stdin/stdout seam: state JSON in, {prompt, state} out.
Static; no board needed.
"""
import json
import os
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

HERE = os.path.dirname(os.path.abspath(__file__))
DETECTOR = os.path.join(HERE, 'release-detector.py')

GH_STUB = '''#!/bin/sh
case "$*" in
  *"repos/techwiz18/retrobb/releases"*) key=retrobb ;;
  *"repos/techwiz18/open-credits/releases"*) key=open-credits ;;
  *) echo "unexpected gh args: $*" >&2; exit 99 ;;
esac
if [ -f "$GH_FIXTURES/$key.code" ]; then
    code=$(cat "$GH_FIXTURES/$key.code")
else
    code=0
fi
if [ "$code" -ne 0 ]; then
    cat "$GH_FIXTURES/$key.stderr" >&2
    exit "$code"
fi
cat "$GH_FIXTURES/$key.json"
'''


def release(rid, tag, name, published, *, draft=False, prerelease=False, repo='techwiz18/retrobb'):
    return {
        'id': rid,
        'tag_name': tag,
        'name': name,
        'html_url': 'https://github.com/%s/releases/tag/%s' % (repo, tag),
        'draft': draft,
        'prerelease': prerelease,
        'published_at': published,
    }


def run_detector(state, releases_by_repo, failures=None):
    """Run the detector with canned gh output. `state` is JSON-able or None."""
    failures = failures or {}
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = os.path.join(tmp, 'bin')
        fixtures = os.path.join(tmp, 'fixtures')
        os.makedirs(bin_dir)
        os.makedirs(fixtures)
        gh = os.path.join(bin_dir, 'gh')
        with open(gh, 'w', encoding='utf-8') as fh:
            fh.write(GH_STUB)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IXUSR)
        keys = {'techwiz18/retrobb': 'retrobb', 'techwiz18/open-credits': 'open-credits'}
        for repo, key in keys.items():
            if repo in failures:
                code, stderr = failures[repo]
                with open(os.path.join(fixtures, key + '.code'), 'w', encoding='utf-8') as fh:
                    fh.write(str(code))
                with open(os.path.join(fixtures, key + '.stderr'), 'w', encoding='utf-8') as fh:
                    fh.write(stderr)
            else:
                data = releases_by_repo.get(repo, [])
                with open(os.path.join(fixtures, key + '.json'), 'w', encoding='utf-8') as fh:
                    if isinstance(data, str):
                        fh.write(data)
                    else:
                        json.dump(data, fh)
        stdin = '' if state is None else json.dumps(state)
        env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ.get('PATH', ''),
                   GH_FIXTURES=fixtures)
        proc = subprocess.run([sys.executable, DETECTOR], input=stdin, capture_output=True,
                              text=True, env=env)
        out = None
        if proc.stdout.strip():
            try:
                out = json.loads(proc.stdout)
            except ValueError:
                out = None
        return proc.returncode, out, proc.stdout, proc.stderr


RETROBB_OLD = release(101, 'v0.7.0-beta.2', 'v0.7.0-beta.2: old', '2026-11-01T10:00:00Z',
                      prerelease=True)
RETROBB_NEW = release(102, 'v0.7.0-beta.3', 'v0.7.0-beta.3: fresh installs',
                      '2026-11-07T18:00:00Z', prerelease=True)
OC_OLD = release(201, 'v0.14.0', 'v0.14.0 — old', '2026-10-20T09:00:00Z',
                 repo='techwiz18/open-credits')
OC_NEW = release(202, 'v0.14.1', 'v0.14.1 — charge access', '2026-11-06T12:00:00Z',
                 repo='techwiz18/open-credits')


def detail(ok, value=''):
    return '' if ok else value


SEEDED_OLD = {'bookmarks': {
    'techwiz18/retrobb': {'id': 101, 'published_at': '2026-11-01T10:00:00Z'},
    'techwiz18/open-credits': {'id': 201, 'published_at': '2026-10-20T09:00:00Z'},
}}
SEEDED_CURRENT = {'bookmarks': {
    'techwiz18/retrobb': {'id': 102, 'published_at': '2026-11-07T18:00:00Z'},
    'techwiz18/open-credits': {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
}}
SEEDED_RETROBB_PENDING = {'bookmarks': {
    'techwiz18/retrobb': {'id': 101, 'published_at': '2026-11-01T10:00:00Z'},
    'techwiz18/open-credits': {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
}}


def main():
    # -- first run seeds both bookmarks and emits no prompt ------------------
    code, out, raw, err = run_detector({}, {
        'techwiz18/retrobb': [RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None
    check('baseline run succeeds with JSON output', ok, detail(ok, (code, raw, err)))
    if ok:
        check('baseline emits no prompt', not out.get('prompt'), out.get('prompt'))
        check('baseline seeds RetroBB bookmark to newest matching release',
              out['state']['bookmarks']['techwiz18/retrobb'] ==
              {'id': 102, 'published_at': '2026-11-07T18:00:00Z'},
              out['state']['bookmarks'].get('techwiz18/retrobb'))
        check('baseline seeds OpenCredits bookmark to newest matching release',
              out['state']['bookmarks']['techwiz18/open-credits'] ==
              {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
              out['state']['bookmarks'].get('techwiz18/open-credits'))

    # -- one pending release: prompt lists it and advances that bookmark -----
    code, out, raw, err = run_detector(SEEDED_RETROBB_PENDING, {
        'techwiz18/retrobb': [RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None and isinstance(out.get('prompt'), str)
    check('one pending produces a prompt', ok, detail(ok, (code, raw, err)))
    if ok:
        prompt = out['prompt']
        for label, needle in [
                ('repo', 'techwiz18/retrobb'),
                ('tag', 'v0.7.0-beta.3'),
                ('name', 'v0.7.0-beta.3: fresh installs'),
                ('url', 'https://github.com/techwiz18/retrobb/releases/tag/v0.7.0-beta.3'),
                ('pre-release flag', 'pre-release: yes'),
                ('gh release view hint', 'gh release view'),
                ('procedure doc pointer', 'docs/ops/release-announcements.md')]:
            present = needle in prompt
            check('prompt includes ' + label, present, detail(present, prompt))
        check('prompt omits the already-bookmarked release',
              'v0.7.0-beta.2' not in prompt and 'v0.14.1' not in prompt, prompt)
        check('bookmark advances to the pending release',
              out['state']['bookmarks']['techwiz18/retrobb'] ==
              {'id': 102, 'published_at': '2026-11-07T18:00:00Z'},
              out['state']['bookmarks'])
        check('unaffected repo bookmark is unchanged',
              out['state']['bookmarks']['techwiz18/open-credits'] ==
              {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
              out['state']['bookmarks'])

    # -- several pending: one prompt, oldest-first per repo, newest advance --
    RETROBB_MID = release(103, 'v0.7.0-beta.4', 'v0.7.0-beta.4: mid',
                          '2026-11-08T10:00:00Z', prerelease=True)
    RETROBB_LATEST = release(104, 'v0.7.0-beta.5', 'v0.7.0-beta.5: latest',
                             '2026-11-09T10:00:00Z', prerelease=True)
    code, out, raw, err = run_detector(SEEDED_OLD, {
        # gh returns newest first; the detector must reorder and keep every one.
        'techwiz18/retrobb': [RETROBB_LATEST, RETROBB_MID, RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None and isinstance(out.get('prompt'), str)
    check('several pending produce one prompt', ok, detail(ok, (code, raw, err)))
    if ok:
        prompt = out['prompt']
        tags = [RETROBB_NEW['tag_name'], RETROBB_MID['tag_name'], RETROBB_LATEST['tag_name'],
                OC_NEW['tag_name']]
        all_listed = all(tag in prompt for tag in tags)
        listed = check('prompt enumerates every pending release, never collapsed',
                       all_listed, detail(all_listed, prompt))
        if listed:
            positions = [prompt.index(tag) for tag in tags[:3]]
            check('RetroBB releases are listed oldest-first',
                  positions == sorted(positions), positions)
        check('bookmarks advance to each repo newest release in the batch',
              out['state']['bookmarks']['techwiz18/retrobb'] ==
              {'id': 104, 'published_at': '2026-11-09T10:00:00Z'} and
              out['state']['bookmarks']['techwiz18/open-credits'] ==
              {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
              out['state']['bookmarks'])
        check('already-bookmarked releases stay out of the prompt',
              'v0.7.0-beta.2' not in prompt and 'v0.14.0' not in prompt, prompt)

    # -- nothing pending: stay quiet and keep state --------------------------
    code, out, raw, err = run_detector(SEEDED_CURRENT, {
        'techwiz18/retrobb': [RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None
    check('none pending runs cleanly', ok, detail(ok, (code, raw, err)))
    if ok:
        check('none pending emits no prompt', not out.get('prompt'), out.get('prompt'))
        check('none pending leaves state unchanged', out['state'] == SEEDED_CURRENT,
              out['state'])
        check('none pending leaves no errors', not out.get('errors'), out.get('errors'))

    # -- drafts never count --------------------------------------------------
    DRAFT_R = release(105, 'v0.7.0-beta.6', 'draft retrobb', None, draft=True, prerelease=True)
    DRAFT_OC = release(203, 'v0.99.0', 'draft open-credits', None, draft=True,
                       repo='techwiz18/open-credits')
    code, out, raw, err = run_detector({}, {
        'techwiz18/retrobb': [DRAFT_R, RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [DRAFT_OC, OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None
    check('draft releases do not seed bookmarks', ok and
          out['state']['bookmarks']['techwiz18/retrobb']['id'] == 102 and
          out['state']['bookmarks']['techwiz18/open-credits']['id'] == 202,
          detail(False, (out and out.get('state'), err)))
    code, out, raw, err = run_detector(SEEDED_CURRENT, {
        'techwiz18/retrobb': [DRAFT_R, RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [DRAFT_OC, OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None
    check('draft releases are never pending',
          ok and not out.get('prompt') and out['state'] == SEEDED_CURRENT,
          detail(ok, (out, err)))

    # -- per-repo pre-release rules -----------------------------------------
    OC_PRE = release(203, 'v0.15.0-beta.1', 'v0.15.0-beta.1 preview',
                     '2026-11-10T10:00:00Z', prerelease=True, repo='techwiz18/open-credits')
    code, out, raw, err = run_detector({}, {
        'techwiz18/retrobb': [RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [OC_PRE, OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None
    check('baseline counts a RetroBB pre-release but ignores an OpenCredits one',
          ok and out['state']['bookmarks']['techwiz18/retrobb']['id'] == 102 and
          out['state']['bookmarks']['techwiz18/open-credits']['id'] == 202,
          detail(ok, (out and out.get('state'), err)))
    seeded = {'bookmarks': {
        'techwiz18/retrobb': {'id': 101, 'published_at': '2026-11-01T10:00:00Z'},
        'techwiz18/open-credits': {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
    }}
    code, out, raw, err = run_detector(seeded, {
        'techwiz18/retrobb': [RETROBB_NEW, RETROBB_OLD],
        'techwiz18/open-credits': [OC_PRE, OC_NEW, OC_OLD],
    })
    ok = code == 0 and out is not None and isinstance(out.get('prompt'), str)
    check('RetroBB pre-release is pending while OpenCredits pre-release is ignored',
          ok and 'v0.7.0-beta.3' in out['prompt'] and 'v0.15.0-beta.1' not in out['prompt'] and
          out['state']['bookmarks']['techwiz18/open-credits'] ==
          {'id': 202, 'published_at': '2026-11-06T12:00:00Z'},
          detail(ok, (out, err)))

    # -- retrieval failure: no prompt for that repo, bookmark unchanged ------
    code, out, raw, err = run_detector(SEEDED_OLD, {
        'techwiz18/retrobb': [RETROBB_NEW, RETROBB_OLD],
    }, failures={'techwiz18/open-credits': (1, 'gh: HTTP 502 Bad Gateway\n')})
    ok = code == 0 and out is not None and isinstance(out.get('prompt'), str)
    check('a failed repo leaves the healthy repo pending and prompting',
          ok and 'v0.7.0-beta.3' in out['prompt'] and 'open-credits' not in out['prompt'],
          detail(ok, (out, err)))
    if ok:
        check('the healthy repo bookmark advances',
              out['state']['bookmarks']['techwiz18/retrobb'] ==
              {'id': 102, 'published_at': '2026-11-07T18:00:00Z'},
              out['state']['bookmarks'])
        check('the failed repo bookmark is unchanged',
              out['state']['bookmarks']['techwiz18/open-credits'] ==
              {'id': 201, 'published_at': '2026-10-20T09:00:00Z'},
              out['state']['bookmarks'])
        check('the failed repo error names the cause', 'techwiz18/open-credits' in out.get('errors', {})
              and '502' in out['errors']['techwiz18/open-credits'], out.get('errors'))
        check('the failure is traced on stderr',
              'techwiz18/open-credits' in err and '502' in err, err)
    code, out, raw, err = run_detector(SEEDED_OLD, {
        'techwiz18/retrobb': [RETROBB_NEW],
        'techwiz18/open-credits': [OC_NEW],
    }, failures={'techwiz18/retrobb': (1, 'gh: auth expired\n'),
                 'techwiz18/open-credits': (1, 'gh: offline\n')})
    ok = code == 0 and out is not None
    check('when every repo fails there is no prompt and state is unchanged',
          ok and not out.get('prompt') and out['state'] == SEEDED_OLD and
          set(out.get('errors', {})) == {'techwiz18/retrobb', 'techwiz18/open-credits'},
          detail(ok, (out, err)))
    code, out, raw, err = run_detector(SEEDED_OLD, {
        'techwiz18/retrobb': 'not journal',
    })
    ok = code == 0 and out is not None
    check('an unparseable gh reply is a retrieval failure, not a reset',
          ok and not out.get('prompt') and
          out['state']['bookmarks']['techwiz18/retrobb'] ==
          {'id': 101, 'published_at': '2026-11-01T10:00:00Z'} and
          'techwiz18/retrobb' in out.get('errors', {}),
          detail(ok, (out, err)))

    # -- malformed state fails loudly without producing a state --------------
    code, out, raw, err = run_detector([], {})
    check('a non-object state is refused', code != 0 and out is None, (code, raw, err))
    code, out, raw, err = run_detector(
        {'bookmarks': {'techwiz18/retrobb': {'id': 1}}}, {})
    check('a bookmark missing its release identity is refused',
          code != 0 and out is None, (code, raw, err))
    finish()


if __name__ == '__main__':
    main()
