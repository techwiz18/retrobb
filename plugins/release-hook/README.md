# release-hook (live-only site plugin)

`POST /release-hook` accepts finished announcement copy for a mapped GitHub
repository and creates a forum topic as the configured author. It ships on the
generated `live` branch only — never on `main` or in release zips — because the
author, repositories and forum mapping are specific to `techwiz.dad/forum`.

## Contract

Request: `POST /release-hook`, JSON `{"repo", "tag", "title", "bbcode"}`
with the shared secret in `X-Release-Hook-Secret`.

- **404 HTML** — plugin disabled, or `release_hook` config block/secret missing
  (kill switches; treated as if the route does not exist).
- **500 `server_error`** — setup incomplete: configured author missing, record
  table missing (run Database updates), blank/non-absolute Board URL, or a
  configured forum id missing. Checked before the request body or secret.
- **403 `forbidden`** — missing or wrong secret header (constant-time compare).
- **400 `bad_json`** — body is not a JSON object.
- **422 `invalid_input`** — with `field` naming `repo`, `tag`, `title` or
  `bbcode` (`repo` must be mapped; trimmed tag 1–100 chars; title 3–120; BBCode
  2–20,000). Input is never shortened, guessed or checked against GitHub.
- **409 `already_announced`** — existing `(repo, tag)` record; carries the
  original `topic_id` and stored absolute `url`. Copy is never edited.
- **429 `rate_limited`** — the configured author's flood window; carries
  `retry_after` and the `Retry-After` header. No topic or record is written.
- **201 `{ok: true, topic_id, url}`** — topic created in the mapped forum by
  the configured author with the submitted title and BBCode; `url` is absolute
  under the configured Board URL.

## Security posture

- **POST only.** The plugin registers only `POST /release-hook`; there is no
  session, CSRF token or browser credential involved. The plugin owns its
  route's authorization (route-matrix "Plugin routes" note).
- **Shared-secret header.** Authentication is `X-Release-Hook-Secret`,
  compared in constant time against `config.php`'s `release_hook.secret`. It
  never uses the Worker proxy credential, an `Authorization` header or the
  query string. The secret is not logged.
- **Fixed author and forums.** `config.php` supplies `author` (username) and
  `forums` (`owner/repo` => forum id). The request cannot choose either; an
  unmapped repo is 422 and author/forums are resolved from config only.
- **Kill switches.** Remove the `release_hook` block (or clear the secret) to
  make the route a 404 immediately; disable the plugin in AdminCP for the same
  404 while keeping the record table and config. Do **not** uninstall — that
  drops the table and forgets what was announced.
- **Durable record.** Migration `001_announcements.sql` creates
  `release_hook_announcements` with a unique key on `(repo, tag)`, written in
  the same transaction as the topic; it has no cascading FK to topics and
  stores `topic_url` so a purged topic still answers 409 with a link. The
  duplicate check precedes the flood window and is re-checked before a `429`,
  so racing calls resolve as one `201` and one `409`.
- **Escaping.** BBCode goes through RetroBB's normal `Topic::create()` path;
  returned titles/URLs are stored and returned as JSON, never interpolated raw
  into HTML by the plugin.
