# Release-hook plugin security posture (live-only)

`plugins/release-hook/` owns one plugin route on the live board:
`POST /release-hook`. The plugin is site-specific (fixed author, repositories
and forum mapping for `techwiz.dad/forum`), ships only on the generated `live`
branch and is excluded from `main` and release zips. Its files, manifest,
migration and full contract are documented beside the plugin on `live`.

- **Method and ownership:** `POST` only. There is no browser session, login or
  CSRF token; the plugin owns its route's authorization, as the route matrix
  requires for plugin routes. A `GET` falls through to the core 404.
- **Authentication:** the dedicated `X-Release-Hook-Secret` header, compared in
  constant time against `config.php`'s `release_hook.secret`. It never uses the
  Worker proxy credential, `Authorization: Bearer`, or a query-string secret,
  and never logs the secret. Missing or wrong secret returns `403` JSON
  `forbidden`.
- **Fixed author and forums:** `config.php` supplies the author username and a
  map of `owner/repo` to forum id; the request cannot choose either. The
  configured author is resolved at request time and every configured forum id
  must exist.
- **Kill switches:** a missing `release_hook` block or empty secret makes the
  route a plain `404` HTML exactly like a disabled plugin (removing config is
  the immediate off switch; disabling in AdminCP is the same). The configured
  record table survives both, so re-enabling never forgets posted releases.
- **Setup-first checks:** with configuration present the handler validates its
  setup (author exists, record table exists, Board URL is absolute, configured
  forums exist) before reading the request body or checking the secret; any
  failure is `500` JSON `server_error`, logged without secrets, so the rollout
  probes cannot mistake an uninstalled hook for a wrong secret.
- **Input and output:** JSON only (`400` `bad_json`, `422` `invalid_input` with
  a `field`, `429` `rate_limited` + `Retry-After`, `409` `already_announced`
  with stored URL, `201` with absolute URL under the Board URL). Finished copy
  is posted through `Topic::create()`; input is never truncated or fetched from
  GitHub.
- **Durability/idempotency:** the plugin migration creates
  `release_hook_announcements` with a unique key on `(repo, tag)`; the record
  and topic commit in one transaction, and the stored absolute `topic_url`
  keeps `409` links working after a topic is purged. No cascading FK ties the
  record to the topic. Uninstalling the plugin is never an off switch. The
  duplicate check precedes the flood window and is re-checked before reporting
  `429`, so a concurrent winner still resolves racing calls as one `201` and
  one `409`.
