#!/usr/bin/env python3
"""Release-announcement detector (spec #14, ticket #18).

Reads detector state JSON on stdin (empty = first run) and prints
{"prompt": <string|null>, "state": {...}, "errors": {<repo>: <reason>}} on
stdout. Calls `gh api` with the existing gh authentication for each repo;
a per-repo fetch failure leaves that repo's bookmark unchanged and is logged
to stderr. The caller commits the returned state only when the prompt send is
accepted, so the bookmark means "last prompted".

State shape: {"bookmarks": {"<owner>/<repo>": {"id": <int>, "published_at": <iso>}}}
"""
import datetime
import json
import subprocess
import sys

# repo -> whether pre-releases are candidates (RetroBB yes, OpenCredits no)
REPOS = {
    'techwiz18/retrobb': True,
    'techwiz18/open-credits': False,
}
PROCEDURE_DOC = 'docs/ops/release-announcements.md'
GH_TIMEOUT = 60


def fail(message):
    print('release-detector: ' + message, file=sys.stderr)
    return 2


def parse_time(value):
    return datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))


def release_key(release):
    return (parse_time(release['published_at']), int(release['id']))


def bookmark_key(bookmark):
    return (parse_time(bookmark['published_at']), int(bookmark['id']))


def fetch_releases(repo):
    proc = subprocess.run(
        ['gh', 'api', 'repos/%s/releases?per_page=100' % repo],
        capture_output=True, text=True, timeout=GH_TIMEOUT,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or 'gh exited %d' % proc.returncode
        raise RuntimeError(detail)
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError('gh returned invalid JSON: %s' % exc)
    if not isinstance(data, list):
        raise RuntimeError('gh returned %s, expected a release list' % type(data).__name__)
    return data


def select_releases(releases, include_prereleases):
    matching = []
    for release in releases:
        if not isinstance(release, dict):
            raise RuntimeError('gh release entry is not an object')
        if release.get('draft'):
            continue
        if release.get('prerelease') and not include_prereleases:
            continue
        if (release.get('id') is None or not isinstance(release.get('published_at'), str)
                or not release.get('published_at') or not isinstance(release.get('tag_name'), str)
                or not release['tag_name'] or not isinstance(release.get('html_url'), str)
                or not release['html_url']):
            raise RuntimeError('gh release entry is missing id, tag_name, html_url or published_at')
        matching.append(release)
    matching.sort(key=release_key)
    return matching


def bookmark_for(release):
    return {'id': release['id'], 'published_at': release['published_at']}


def build_prompt(pending):
    lines = ['Release announcements pending (%d):' % len(pending), '']
    for index, (repo, release) in enumerate(pending, 1):
        lines.extend([
            '%d. repo: %s' % (index, repo),
            '   tag: %s' % release['tag_name'],
            '   name: %s' % (release.get('name') or release['tag_name']),
            '   url: %s' % release['html_url'],
            '   pre-release: %s' % ('yes' if release.get('prerelease') else 'no'),
            '',
        ])
    lines.extend([
        'Fetch full release notes with: gh release view <tag> --repo <repo>',
        'Follow %s for announcement copy, posting, retries and failure reporting.' % PROCEDURE_DOC,
    ])
    return '\n'.join(lines)


def main():
    raw_state = sys.stdin.read()
    if not raw_state.strip():
        state = {}
    else:
        try:
            state = json.loads(raw_state)
        except ValueError as exc:
            return fail('state is not valid JSON: %s' % exc)
    if not isinstance(state, dict):
        return fail('state must be a JSON object')
    bookmarks = state.get('bookmarks', {})
    if not isinstance(bookmarks, dict):
        return fail('state.bookmarks must be an object')
    for repo, bookmark in bookmarks.items():
        if not isinstance(bookmark, dict) or 'id' not in bookmark or not bookmark.get('published_at'):
            return fail('state.bookmarks[%s] must hold id and published_at' % repo)
        try:
            bookmark_key(bookmark)
        except (AttributeError, TypeError, ValueError):
            return fail('state.bookmarks[%s] has an invalid id or published_at' % repo)

    next_state = dict(state)
    next_bookmarks = dict(bookmarks)
    next_state['bookmarks'] = next_bookmarks
    errors = {}
    pending_batches = []

    for repo, include_prereleases in REPOS.items():
        try:
            releases = fetch_releases(repo)
            matching = select_releases(releases, include_prereleases)
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as exc:
            errors[repo] = str(exc)
            print('release-detector: %s: %s' % (repo, exc), file=sys.stderr)
            continue
        if not matching:
            continue
        bookmark = next_bookmarks.get(repo)
        if bookmark is None:
            next_bookmarks[repo] = bookmark_for(matching[-1])
            continue
        newer = [rel for rel in matching if release_key(rel) > bookmark_key(bookmark)]
        if not newer:
            continue
        pending_batches.append((repo, newer))
        next_bookmarks[repo] = bookmark_for(newer[-1])

    pending = [(repo, release) for repo, batch in pending_batches for release in batch]
    prompt = build_prompt(pending) if pending else None
    print(json.dumps({'prompt': prompt, 'state': next_state, 'errors': errors}))


if __name__ == '__main__':
    sys.exit(main() or 0)
