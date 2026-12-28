# Release announcements: house style and procedure

The RetroBB session announces GitHub releases for `techwiz18/retrobb` and
`techwiz18/open-credits` in each project's `updates-releases` forum, as
TechWiz18, through the live-only `release-hook` plugin. The 15-minute detector
sends one batched prompt listing every pending release (repo, tag, name, URL,
pre-release flag); this page is the procedure for the copy, posting, retries,
failure reporting, recovery and operator runbook.

Process each repo's pending releases oldest-first. One release's failure never
holds up the next release in the batch.

## Reading the notes

- Fetch the full release notes with `gh release view <tag> --repo <repo>`. Use
  the release's `html_url` for the mandatory first-line link; the hook never
  calls GitHub and trusts the finished copy.
- Announce every release the detector prompts: drafts never count, RetroBB
  includes pre-releases, and OpenCredits only prompts stable releases. Releases
  before the detector started are not backfilled. The detector's bookmark means
  "last prompted", never "last posted".
- Never drop a breaking change, schema or migration step, permission change, or
  install or upgrade instruction. Keep the notes' wording verbatim for those
  items rather than paraphrasing or summarising them away.
- A deliberately skipped release gets no durable record and no GitHub issue;
  name its tag and the reason in the session reply.

## House style

### Title

`<tag> — <name>`

- Both projects are at 1.0 or later, so do not add a `Beta` prefix. Pre-release
  status (`-beta.N`, `-rc.N`) is carried by the tag itself; add no extra marker.
- `<name>` is the GitHub release name with the leading tag and any following
  `:` / `—` / `-` separator stripped, then the first letter capitalised. For
  example tag `v1.0.1` with name `v1.0.1: Some fixes` becomes
  `v1.0.1 — Some fixes`.
- If the release name is empty or is only the tag, use `<tag>`.
- The title is capped at 120 characters. If the whole title would exceed 120,
  truncate the name at a word boundary keeping `<tag> — ` intact; if that
  still exceeds 120, use `<tag>`. Never lose the tag.

### Body and closing line

In order:

1. Mandatory first line:
   `[b]<tag>[/b] — [url=<release html_url>]full release notes[/url]`
2. A single flat `[list]` of 3–6 items, each:
   `[*] [b]<Theme>[/b] — <sentence>.`
   Put a breaking change first:
   `[*] [b]Breaking — <Theme>[/b] — <what changed and what to do>.`
3. A closing upgrade line, always.

Use the release notes' Highlights as the model and main source: mirror their
user-facing themes and human phrasing instead of reciting every Fixed, Changed
or Security item like a changelog. Add a bullet from another section only when
it matters to users, or when a hard-rule item below requires it. Summarise in
your own words with user-facing impact first. Drop internal-only detail such as
tests, CI, refactors and internal names, but the hard rule above wins: breaking
changes, schema/migration steps, permission changes and install/upgrade
instructions are never dropped and keep the notes' wording.

A notes-light release (one theme) may use two plain sentences instead of the
list. No section headings, and no mandatory links other than the release-notes
link on the first line.

Closing upgrade line:

- **RetroBB:** use the notes' own Install/Upgrade text verbatim when present.
  Otherwise:
  `[b]Upgrade:[/b] upload the release zip, then run the database updates from AdminCP.`
- **OpenCredits:** use
  `[b]Upgrade:[/b] upload the newer release zip, then AdminCP → Add-ons → OpenCredits → Upgrade.`
  When the notes state there is no schema or upgrade step, use
  `No schema or upgrade step; install as usual.`

### Markdown to BBCode

| Markdown | BBCode |
|---|---|
| Headings | Dropped; the theme becomes a bullet label, and Install/Upgrade headings become closing lines |
| `**bold**` / `*italic*` | `[b]...[/b]` / `[i]...[/i]` |
| Inline code | Plain text (there is no inline code tag; `[code]` is a block) |
| Bullets | One flat `[list]`, with nested levels flattened |
| `[label](url)` | `[url=url]label[/url]` |
| Tables | Rewritten as bullets only when user-facing; otherwise dropped |
| Images and HTML | Dropped |
| Quotes | `[quote]` only when user-facing |
| Fenced code | `[code]` outside the list, only for copy-paste config |
| Bare URLs | Left as-is |

Strip the redundant top title line from the notes.

### BBCode guardrails

- Avoid literal sequences that would parse as supported BBCode tags. There is
  no escape: rephrase or insert a space.
- Never write `@name`. Mentions autolink and send alerts, and creating a topic
  emits mention alerts for them.

### Caps and condensation

- Hard caps: title 120 characters, body (`bbcode`) 20,000 characters. The hook
  never truncates; it returns `422 invalid_input` naming the bad field instead.
- Generation must never exceed the caps. For an over-long body, condense in this
  order: shorten bullet prose, then drop lowest-priority bullets, then stop.
- Always keep the first line, breaking-change bullets and the closing upgrade
  line. Never truncate mid-sentence or split an announcement across posts or
  topics. Treat it as a failure only if the mandatory parts alone cannot fit.

## Posting through the hook

Public endpoint: `https://techwiz.dad/forum/release-hook` (through the Worker).
Do not call the origin host (`forum.techwiz.dad`): it answers a direct POST
with a 301, which turns the POST into a GET and then 404s. Never follow
redirects on POST.

Request: `POST` JSON

```json
{"repo": "techwiz18/retrobb", "tag": "v1.0.1", "title": "Beta v1.0.1 — Some fixes", "bbcode": "..."}
```

Header: `X-Release-Hook-Secret: <secret>` (no `Authorization` header, no query
string). All four fields are required: `repo` must be mapped in server config,
`tag` is trimmed and at most 100 characters, `title` is trimmed 3–120
characters, and `bbcode` is trimmed 2–20,000 characters. The caller cannot
choose the author or forum; server config fixes them (live: TechWiz18;
`techwiz18/retrobb` → forum 2, `techwiz18/open-credits` → forum 7).

The caller's secret lives at `~/.config/retrobb/release-hook-secret` on the
operator account, mode 600, and is read at call time. The operator writes it
together with the server `config.php` value. The secret never appears in git,
prompts, automation state, session replies, logs or failure issues.

Call with a 30-second timeout, for example:

```sh
curl -sS --max-time 30 -X POST https://techwiz.dad/forum/release-hook \
  -H 'Content-Type: application/json' \
  -H "X-Release-Hook-Secret: $(cat ~/.config/retrobb/release-hook-secret)" \
  --data-binary @announcement.json
```

Replies (JSON unless noted; error strings are part of the contract, so match on
the status, `error` and `field` rather than prose):

| Status | Reply | Meaning |
|---|---|---|
| `201` | `{"ok":true,"topic_id":N,"url":"..."}` | Posted; `url` is the full public topic URL |
| `409` | `{"ok":false,"error":"already_announced","topic_id":N,"url":"..."}` | Already recorded; copy is never edited. Purged or deleted topics still return the stored URL |
| `429` | `{"ok":false,"error":"rate_limited","retry_after":N}` plus `Retry-After` header | Author flood window; nothing was posted or recorded |
| `400` | `{"ok":false,"error":"bad_json"}` | Request was not parseable JSON or not an object |
| `403` | `{"ok":false,"error":"forbidden"}` | Wrong or missing secret |
| `404` | HTML (not JSON) | Plugin disabled, missing, or `release_hook` settings/secret missing (kill switch) |
| `422` | `{"ok":false,"error":"invalid_input","field":"repo\|tag\|title\|bbcode"}` | A field failed validation; nothing was posted or recorded |
| `500` | `{"ok":false,"error":"server_error"}` | Hook setup incomplete (author, record table, Board URL, configured forum) or unexpected failure; details are logged server-side without secrets |

Setup is validated before the request is read or the secret is checked, so a
wrong secret against broken setup returns `500`, not `403`. The record check
for `(repo, tag)` runs before the flood window, so a resend of an already
announced release returns `409`, not `429`.

## Retry matrix

A resend is always the same `repo` + `tag` request; copy may be fixed only for
`400`/`422`. A `201` means the earlier try never landed; a `409` means it did.

- `201` or `409` → done. On `409`, report the returned topic URL. Never try to
  edit the post.
- `429` → wait the `Retry-After` seconds (or `retry_after` from the JSON), then
  resend. Up to 5 resends, then report failure.
- Timeout (30 s), connection error, `502`, `503`, `504`, or Cloudflare
  `520`–`524` → resend after 30 s, then 2 min, then 10 min; then report
  failure (three resends, four attempts total).
- `400` or `422` → fix the copy or request according to the reply (named field
  or bad JSON) and resend once; if it still fails, report failure.
- `403`, `404`, `500` → report failure immediately; no retry.

## Failure reporting

When a release still fails after its retry budget:

- Report it in the RetroBB session reply.
- Open one GitHub issue per failed release in `techwiz18/retrobb` containing the
  repo, the tag, the reply received, and the finished copy (title and BBCode).
  Include the finished copy verbatim so it can be pasted by hand. Never include
  the secret.
- Nothing is posted to the forum for a failed release. Close the issue once the
  post succeeds, with the topic link.
- For a partly posted batch, the bookmark has already advanced so there is no
  automatic re-prompt. The session reply must list every unposted tag so the gap
  is visible; failed ones also get their issues.
- A deliberately skipped release gets no durable record and no issue; name its
  tag and reason in the session reply.

## Manual recovery

- **Normal "announce `<repo>` `<tag>`" request:** fetch the notes, write the copy
  to house style and POST it through the hook like any prompted release. This is
  safe even if the post may already exist: `201` posts it, and `409` confirms it
  already exists and returns the original URL.
- **Hook broken:** paste the finished copy from the failure issue into the right
  `updates-releases` forum as TechWiz18 by hand, then close the failure issue
  with the topic link. The hook has no record of that manual post, so a later
  hook call for the same repo and tag would duplicate it. Before announcing
  anything on request, the session therefore checks for a closed failure issue
  on that repo and tag; if one exists, treat the release as announced and point
  to its closed issue/topic instead of posting again.

## Runbook

### Rollout order

1. Owner backs up the live database and `config.php`.
2. Implementer pushes the live build; owner clicks cPanel **Update from Remote
   → Deploy**.
3. Owner confirms database updates succeeded (no AdminCP banner; otherwise run
   **AdminCP → Maintenance → Database updates**). The plugin arrives disabled.
4. Owner generates the secret, writes the caller's file, and adds the
   `release_hook` block to server `config.php`.
5. Owner enables `release-hook` in **AdminCP → Plugins**.
6. RetroBB session runs the two no-post probes with the stored secret.
7. RetroBB session starts the detector last, seeded to the newest releases so
   nothing is announced on start.

### No-post probes

POST to `https://techwiz.dad/forum/release-hook` with the same request shape as
a real announcement, using no mapped repo:

1. A deliberately wrong secret, e.g. `X-Release-Hook-Secret: deliberately-wrong`
   → expect `403` JSON `{"ok":false,"error":"forbidden"}`.
2. The stored secret from `~/.config/retrobb/release-hook-secret` with an
   unmapped `repo` (for example `example/unmapped`) → expect `422` JSON
   `{"ok":false,"error":"invalid_input","field":"repo"}`.

Example probe body (use any valid `tag`, `title` and `bbcode`):

```json
{"repo":"example/unmapped","tag":"probe","title":"Probe","bbcode":"Probe"}
```

Neither probe posts or records anything. Their readings:

- `404` → plugin not enabled, not deployed, or settings/secret missing.
- `403` on the stored secret → secret mismatch between `config.php` and the
  caller file.
- `500` → setup incomplete: database updates/record table, author, Board URL
  or a configured forum.
- `403` then `422` naming `repo` → pass. This proves route, plugin enable,
  settings, secret, author, record table and Board URL. The first real release
  proves the write path. No staff-only test topic is added.

### Secret generation and rotation

Generate 64 hex characters (32 random bytes):

```sh
php -r 'echo bin2hex(random_bytes(32)), PHP_EOL;'
```

Write the caller file on the operator account with mode 600, holding only the
secret:

```sh
install -d -m 700 ~/.config/retrobb
(umask 077; printf '%s\n' '<64 hex>' > ~/.config/retrobb/release-hook-secret)
```

Add the block to server `config.php`:

```php
'release_hook' => [
    'secret' => '<64 hex>',
    'author' => 'TechWiz18',
    'forums' => [
        'techwiz18/retrobb' => 2,
        'techwiz18/open-credits' => 7,
    ],
],
```

Rotation needs no redeploy: pause the detector, update the server `config.php`
value and `~/.config/retrobb/release-hook-secret` together, re-run the no-post
probes, then resume. There is no dual-secret overlap window.

### Off switches

In order of preference:

1. **Pause the detector first** before any planned stop, deploy, config edit or
   rotation. In-flight releases wait and are caught up on resume instead of
   failing and burning the bookmark.
2. **Remove the `release_hook` settings** from `config.php` → immediate `404`
   with no AdminCP click; files and record table are kept.
3. **Disable `release-hook` in AdminCP → Plugins** → the same `404`; table and
   config are kept. Use this for an extended stop or suspect code.
4. **Rotate the secret** in `config.php` and the caller file together (pause →
   rotate both → re-probe → resume) when the secret may have leaked.
5. **Never use Uninstall as an off switch.** It deletes the plugin, settings
   and record table, forgetting what was already announced and allowing
   duplicates later.

Rollout abort before the detector starts: leave the plugin disabled or remove
the settings.

## Security posture

- Route `POST /release-hook` only. It is a plugin route, so it uses no session
  and no CSRF token; the plugin owns its authorization. Do not send the Worker's
  proxy credential (`X-Hub-Worker`), `Authorization: Bearer`, or a secret in the
  query string.
- Authentication is the `X-Release-Hook-Secret` header compared in constant
  time against the configured secret. Missing `release_hook` settings or a
  blank secret behaves as a 404 (HTML); a disabled plugin or absent route is
  the core 404 (HTML). Both are immediate kill switches.
- Setup is checked first: configured author exists, record table exists, Board
  URL is configured and absolute, and every configured forum exists. Failure is
  `500 server_error`, logged server-side without secrets; this happens before
  reading the request or checking the secret.
- The caller cannot choose the author or forum: both come from server config.
  The hook trusts finished copy, never calls GitHub, never truncates, and never
  edits a published topic.
- The record row and topic are created in one transaction with a unique
  `(repo, tag)` key. Simultaneous calls resolve as one `201` and one `409`, not
  a duplicate or `500`. The absolute `topic_url` is stored at post time, so a
  purged or deleted topic still answers `409` with a stored link. The record
  survives settings removal, disabling the plugin and topic deletion; only
  uninstall drops the table, which is why uninstall is forbidden as an off
  switch.
- The plugin is live-only: it is carried forward from `live` and excluded from
  the runtime set and release zips, so a normal RetroBB install never exposes
  this endpoint.
