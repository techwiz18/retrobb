# Modern forum software: feature research for a RetroBB gap analysis

Compiled 2027-01-01. Primary sources only (vendor docs, release notes, repositories, vendor forums).

## Method and limits (read first)

- **Web search was unavailable** (API key rejected, HTTP 401), so every source was fetched by known URL.
- **`?` means "not verified", not "absent".** No cell claims absence. Before calling something a differentiator, check the platform.
- **Invision Community is under-covered.** Its site is behind Cloudflare, and the Wayback Machine rate-limited after a few fetches. Its marks rest on the [5.1.2 release notes][i-512], the [docs index][i-docs] and a [5.1 blog post][i-news]. Many of its marks are inferred from a bug-fix line that names the feature: good evidence it exists, none about its depth.
- **XenForo:** some community threads are blocked, so 2.3/2.4 feature claims often cite the "Have you seen…?" listing pages (title and excerpt). XenForo 2.4 is a **preview, not released**. XenForo's community pages answer some automated requests with HTTP 403; the four such links opened for the fetch tool or RSS earlier but may need a browser.
- Evidence from source files and locale strings shows the feature exists in code, not how polished it is.

## Versions surveyed

| Platform | Latest seen | Stack | Runs on cheap shared PHP hosting? |
|---|---|---|---|
| Discourse | [v2026.12.0, 2026-12-22][d-rel] | [Ruby, PostgreSQL, Redis][d-readme] | No |
| Flarum | [2.1.2, 2026-12-30][f-rel] | [PHP 8.3+, MySQL/MariaDB/SQLite/PostgreSQL][f-inst] | Yes, with caveats: [cron wanted][f-queue] for scheduler/queue |
| NodeBB | [4.17.4, 2026-12-28][n-rel] | [Node 22+, MongoDB/Redis/PostgreSQL][n-readme] | No |
| XenForo | [2.3.x stable, 2.4 pre-beta][x-hys1] | PHP + [MySQL, FTP install][x-inst] | Yes; [cron optional][x-cron] |
| Invision Community | [5.1.2, 2026-12-16][i-rel] | PHP (commercial) | Not verified |
| Apache Answer | [2.0.4, 2026-12-21][a-rel] | [Go + React][a-readme] | No |

## Notable capabilities per platform

### Discourse
- [Monthly releases plus a six-monthly extended-support release][d-rel].
- [Trust levels][d-trust], a unified [review queue][d-review], [watched words][d-words], [screened IPs][d-ip].
- Deep email: [reply-by-email][d-replymail], [email-in][d-mailin], [mailing-list mode][d-mlist], [digests][d-digest].
- Recent: [built-in MCP server, Ask AI, richer WYSIWYG][d-r9]; [AI content labelling in core composer, admin assistant][d-r11]; [new chat-first theme, slow-mode group exemptions][d-r12]; [new category admin, AI image captions][d-r7].
- Many features are [plugins shipped in the main repo][d-plugins] (solved, polls, reactions, chat, captcha, gamification).

### Flarum 2.x
- Small core; [most features are bundled extensions][f-ext] listed in the [default install][f-bundle] (AI, audit, approval, GDPR, messages, MCP, OAuth provider, realtime, statistics).
- [Extension manager installs and updates from the admin panel, including on shared hosts][f-ext] — the most relevant idea for RetroBB's audience.
- [2.1: web app manifest, OpenSearch, mail bounce handling, OAuth provider, "via" byline for API/MCP posts, high-contrast theme fixes][f-log].
- Polls, drafts, uploads, sitemap, best answer, merge/split, social login come from third-party (mostly FriendsOfFlarum) extensions.

### NodeBB 4.x
- [Real-time over websockets, REST read/write APIs, plugins][n-readme]; [ActivityPub federation][n-ap].
- [4.17: poll federation, federated topic lock, view transitions, ICU plurals, rel="me" link verification, analytics retention, restore groups on unban][n-r17].
- Defaults expose [reputation gates, post queue, flags, digests, image handling, HSTS/CORS headers][n-def].
- [Default plugin set][n-pkg]: 2FA, composer, DB search, emoji, link preview, mentions, spam-be-gone, web push, themes, widgets.

### XenForo 2.3 / 2.4
- 2.3 (released line): [dark mode, WebP optimisation, webhooks, OAuth2 SSO, content embedding, featured content][x-hys3]; [passkeys, trending content, direct-message search][x-hys2].
- 2.4 previews: [Tiptap 3 editor with task lists and tables, server-side video conversion, per-user upload quotas, libvips, application log][x-hys1]; [chunked uploads, direct-message labels, add-on update notices, PWA manifest editing][x-hys2].
- Strong moderation: [warning points][x-warn], [spam cleaner][x-clean], [registration spam checks][x-spam], [discouragement][x-disc].
- [Forum types: discussion, article, question, suggestion][x-types]. Media gallery, resource manager and Elasticsearch search are [paid add-ons][x-es].
- [Scheduled tasks run on page loads by default][x-cron] — the pattern RetroBB needs for "no required cron".

### Invision Community 5
- [Frequent security and bug-fix releases (5.0.x and 5.1.x in parallel)][i-rel].
- [5.1: achievement point caps and staff boost, restricted tags and tag suggestions][i-news].
- [5.1.2 notes touch messenger, digests, push/PWA, approval queue, reports, polls, clubs, REST/GraphQL, webhooks, MFA, solved answers, leaderboard, Elasticsearch, realtime][i-512].
- [Docs also list content view limits, community experts, content assignment, audit logs, invites/referrals, advertising, Zapier, commerce, courses, events, gallery, downloads, blogs][i-docs].

### Apache Answer (brief; Q&A rather than forum)
- [2.0: AI assistant, MCP server, API keys, editor plugins][a-r20].
- [2.0.4: scoped expiring personal access tokens, AI draft translation, security hardening of visibility checks][a-rel].
- [Reputation privileges][a-priv], [badges][a-badge], [revision review][a-review]; SSO, captcha, Akismet, search and storage via [plugins][a-xoauth].

## Consolidated feature matrix

**Marks:** **C** core · **B** bundled extension/plugin (ships with it) · **E** separate extension or paid add-on · **?** not verified. Numbers or the mark itself link to the source. C/B distinctions for XenForo and Invision are approximate where only a release note names the feature.

**Shared PHP?** (PHP + MySQL, no Node, no daemon, cron optional): **Y** straightforward · **P** partial or needs care · **N** not realistic. Feasibility and "how" notes are this report's engineering judgement, not sourced claims.


### Reading and navigation

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Unread / new-post tracking | [**C**][d-unread] | [**C**][f-log] | [**C**][n-ltopic] | [**C**][x-aread] | ? | ? | Y | per-user read markers in MySQL |
| Latest / new / top / trending lists | [**C**][d-lists] | ? | [**C**][n-def] | [**C**][x-hys2] | [**C**][i-docs] | ? | Y | indexed queries; cache trending scores |
| Keyboard shortcuts | [**C**][d-keys] | ? | ? | ? | ? | ? | Y | small vanilla JS |
| Tags | [**C**][d-tags] | [**B**][f-tags] | [**C**][n-tags] | [**C**][x-tags] | [**C**][i-news] | [**C**][a-merge] | Y | join table |
| Thread types: Q&A / accepted answer | [**B**][d-solved] | [**E**][f-xbest] | [**E**][n-xqa] | **C** [1][x-types] [2][x-asolve] | [**C**][i-512] | [**C**][a-accept] | Y | one flag on the post |
| Live updates without reload | [**C**][d-readme] | [**B**][f-realtime] | [**C**][n-readme] | ? | [**C**][i-512] | ? | P | short polling only; websockets need a daemon |
| Related / featured / suggested content | ? | ? | [**C**][n-def] | **C** [1][x-hys2] [2][x-hys3] | [**C**][i-512] | ? | Y | MySQL FULLTEXT or tag overlap |

### Posting, editor, media

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Rich-text (WYSIWYG) editor | [**C**][d-r9] | ? | ? | **C** [1][x-hys1] [2][x-hys2] | ? | ? | Y | vendored JS editor; keep textarea fallback |
| Markdown / BBCode | [**C**][d-r9] | **B** [1][f-markdown] [2][f-bbcode] | [**C**][n-pkg] | [**C**][x-bb] | ? | [**C**][a-readme] | Y |  |
| Server-saved drafts | [**C**][d-drafts] | [**E**][f-xdrafts] | [**C**][n-lmod] | ? | ? | [**C**][a-draft] | Y | autosave by XHR |
| File / image attachments, paste upload | [**C**][d-up] | [**E**][f-xup] | [**C**][n-def] | [**C**][x-attach] | [**C**][i-512] | ? | Y | PHP upload limits apply; paste is JS |
| Resumable / chunked large uploads | ? | ? | ? | [**E**][x-hys2] | ? | ? | Y | XF row is 2.4 preview (unreleased) |
| Image resize / optimise / EXIF strip | [**C**][d-imgopt] | ? | [**C**][n-def] | **C** [1][x-hys3] [2][x-hys1] | ? | ? | P | needs GD/Imagick; run at upload |
| Link previews / media embeds | [**C**][d-onebox] | ? | [**C**][n-pkg] | **C** [1][x-media] [2][x-hys3] | [**C**][i-512] | [**E**][a-xembed] | P | server fetch needs SSRF guard + curl |
| Video transcoding | ? | ? | ? | [**E**][x-hys1] | ? | ? | N | 2.4 preview; needs converter |
| GIF picker | ? | ? | ? | [**C**][x-hys1] | [**C**][i-512] | ? | P | third-party API key |
| Polls | [**B**][d-poll] | [**E**][f-xpoll] | [**E**][n-xpoll] | [**C**][x-apoll] | [**C**][i-512] | ? | Y |  |
| @mentions | [**C**][d-mention] | [**B**][f-mentions] | [**C**][n-pkg] | [**C**][x-mention] | [**C**][i-512] | ? | Y | parse on save |
| Task lists / tables in posts | [**B**][d-plugins] | ? | ? | [**C**][x-hys1] | ? | ? | Y | XF row is 2.4 preview |
| Edit history / diffs | [**C**][d-rev] | ? | [**C**][n-diffs] | ? | ? | [**C**][a-review] | Y | revision table |
| Wiki (community-editable) posts | [**C**][d-wiki] | ? | ? | ? | ? | ? | Y | permission flag |
| Scheduled posts | ? | [**E**][f-sched] | [**C**][n-sched] | ? | ? | ? | Y | publish lazily: filter publish_at <= NOW() |
| AI writing help / translation | [**B**][d-r9] | [**B**][f-bundle] | ? | ? | ? | [**C**][a-rel] | P | external paid API; not retro-forum priority |

### Notifications, email, subscriptions

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| In-app notification centre / alerts | [**C**][d-alert] | [**B**][f-subscriptions] | [**C**][n-notif] | [**C**][x-aalerts] | [**C**][i-512] | ? | Y |  |
| Watch/follow threads (email on reply) | [**C**][d-alert] | [**B**][f-subscriptions] | [**C**][n-follow] | [**C**][x-hys2] | [**C**][i-512] | ? | Y | send after response or small queue |
| Follow category/tag; mute/ignore levels | [**C**][d-watch] | [**E**][f-xftags] | [**C**][n-ltopic] | ? | ? | ? | Y |  |
| Periodic digest / summary email | [**C**][d-digest] | ? | [**C**][n-digest] | [**C**][x-digest] | [**C**][i-512] | ? | P | needs cron or lazy trigger on page hit; shared-host mail caps |
| Unsubscribe from email | [**C**][d-unsub] | ? | [**C**][n-def] | ? | ? | ? | Y | signed token link |
| Reply-by-email / post-by-email / mailing-list mode | **C** [1][d-replymail] [2][d-mailin] [3][d-mlist] | ? | ? | ? | ? | ? | P | IMAP/POP polling needs cron; low value |
| SMTP configuration | ? | [**C**][f-mail] | [**C**][n-def] | [**C**][x-mail] | ? | [**C**][a-smtp] | Y | small SMTP client or mail() |
| Bounce / complaint handling | ? | [**C**][f-mail] | ? | ? | ? | ? | P | provider webhooks |
| Browser / web push | [**C**][d-push] | ? | [**E**][n-xpush] | [**C**][x-pwa] | [**C**][i-512] | ? | P | VAPID signing in PHP (openssl + curl); send in-request or queued |

### Profiles and social

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Avatars, bio, custom profile fields | **C** [1][d-profile] [2][d-grav] | **E** [1][f-xbio] [2][f-xfields] | [**C**][n-def] | [**C**][x-fields] | [**C**][i-512] | ? | Y |  |
| Private / direct messages | [**C**][d-chat] | [**B**][f-messages] | [**C**][n-chat] | [**C**][x-aconv] | [**C**][i-512] | ? | Y |  |
| Real-time chat rooms | [**B**][d-chat] | ? | **C** [1][n-chat] [2][n-lmod] | ? | ? | ? | P | polling only; heavy for shared hosts |
| Reactions / likes / votes | [**B**][d-react] | [**B**][f-likes] | [**C**][n-def] | **C** [1][x-react] [2][x-vote] | [**C**][i-512] | [**C**][a-priv] | Y |  |
| Badges / trophies / reputation / leaderboard | [**C**][d-badge] | [**E**][f-xgame] | **C** [1][n-rewards] [2][n-def] | [**C**][x-trophy] | **C** [1][i-news] [2][i-512] | [**C**][a-badge] | Y | award on write, not by cron |
| User groups with permissions | [**C**][d-group] | ? | [**C**][n-groups] | [**C**][x-perm] | [**C**][i-docs] | ? | Y |  |
| Auto promotion / trust levels | [**C**][d-trust] | ? | [**C**][n-def] | [**C**][x-promo] | [**C**][i-512] | [**C**][a-priv] | Y | evaluate at login/post |
| Ignore / block user | [**C**][d-ignore] | [**E**][f-xignore] | [**C**][n-blocks] | [**C**][x-suser] | [**C**][i-512] | ? | Y |  |
| Follow users / profile posts | ? | ? | [**C**][n-def] | [**C**][x-aprofpost] | ? | ? | Y |  |
| Bookmarks | [**C**][d-bm] | ? | [**C**][n-bm] | ? | ? | [**C**][a-bm] | Y |  |
| Member directory / online status | **C** [1][d-userdir] [2][d-status] | ? | [**C**][n-def] | ? | ? | ? | Y | online = last_seen cutoff |

### Search

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Full-text search with filters | [**C**][d-search] | [**C**][f-log] | [**B**][n-pkg] | [**C**][x-asearch] | [**C**][i-512] | [**C**][a-i18n] | Y | MySQL FULLTEXT |
| External search engine option | ? | ? | ? | [**E**][x-es] | [**C**][i-512] | [**E**][a-xmeili] | N | Elasticsearch/Meili unavailable on shared hosting |
| Private-message search | ? | ? | ? | [**C**][x-hys2] | [**C**][i-512] | ? | Y |  |
| Browser OpenSearch provider | ? | [**C**][f-log] | ? | ? | ? | ? | Y | one XML file |

### Moderation and anti-spam

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Report/flag + review queue | [**C**][d-review] | [**B**][f-flags] | [**C**][n-flags] | [**C**][x-warn] | [**C**][i-512] | **C** [1][a-flag] [2][a-review] | Y |  |
| First-post / new-user approval queue | [**C**][d-queue] | [**B**][f-approval] | **C** [1][n-queue] [2][n-def] | [**C**][x-spam] | [**C**][i-512] | [**C**][a-review] | Y |  |
| Warnings with points and automatic actions | ? | ? | ? | [**C**][x-warn] | ? | ? | Y |  |
| Suspend / timed ban / silence | [**C**][d-silence] | [**B**][f-suspend] | [**C**][n-bans] | [**C**][x-ban] | ? | [**C**][a-suspend] | Y | expiry checked at request |
| IP / email bans and DNSBL | **C** [1][d-ip] [2][d-semail] | [**E**][f-xbanip] | [**C**][n-blacklist] | **C** [1][x-ban] [2][x-spam] | ? | ? | Y | DNSBL via PHP DNS lookups |
| Word filter / censor | [**C**][d-words] | ? | ? | [**C**][x-censor] | ? | ? | Y |  |
| Move / merge / split threads | [**C**][d-mover] | **E** [1][f-xmerge] [2][f-xsplit] | **C** [1][n-merge] [2][n-fork] | **C** [1][x-amove] [2][x-batch] | ? | ? | Y | transactional SQL |
| Lock / pin | [**C**][d-timers] | **B** [1][f-lock] [2][f-sticky] | [**C**][n-ltopic] | [**C**][x-sthread] | [**C**][i-512] | ? | Y |  |
| Timed close, slow mode | **C** [1][d-timers] [2][d-r12] | ? | [**C**][n-def] | ? | ? | ? | Y | timestamp checks, no cron |
| Rate limits / post delay | [**C**][d-rate] | ? | [**C**][n-def] | [**C**][x-sec] | ? | [**C**][a-priv] | Y |  |
| CAPTCHA | [**B**][d-captcha] | [**E**][f-xrecaptcha] | [**E**][n-xspam] | **C** [1][x-sec] [2][x-spam] | ? | [**E**][a-xcap] | Y | honeypot, Q&A, or third-party widget |
| Spam database / Akismet | ? | [**B**][f-akismet] | [**E**][n-xspam] | [**C**][x-spam] | ? | [**E**][a-xakis] | Y | HTTP call at signup/post (StopForumSpam) |
| One-click spammer cleanup | ? | [**E**][f-xantispam] | ? | [**C**][x-clean] | ? | ? | Y |  |
| Stealth discouragement of trolls | ? | ? | ? | [**C**][x-disc] | ? | ? | Y |  |
| Staff action / audit log | [**C**][d-log] | [**B**][f-audit] | [**C**][n-events] | [**C**][x-logs] | [**C**][i-docs] | ? | Y | append-only table |

### Admin and operations

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Admin dashboard and statistics | [**C**][d-r9] | [**B**][f-statistics] | [**C**][n-def] | [**C**][x-logs] | [**C**][i-512] | ? | Y |  |
| Themes / styles with dark variant | **C** [1][d-theme] [2][d-dark] | **C** [1][f-themes] [2][f-log] | [**C**][n-themes] | **C** [1][x-style] [2][x-hys3] | [**C**][i-512] | **C** [1][a-dark] [2][a-css] | Y | CSS variables |
| Plugin / add-on system | [**C**][d-plugins] | [**C**][f-ext] | [**C**][n-readme] | [**C**][x-addons] | ? | [**C**][a-readme] | Y | PHP hooks |
| Install / update from web UI | ? | [**B**][f-package-manager] | ? | **C** [1][x-inst] [2][x-upg] | [**C**][i-512] | ? | Y | FTP-friendly installer + migrations |
| Built-in backups | [**C**][d-backup] | ? | ? | ? | ? | ? | P | chunk the dump to fit max_execution_time |
| Announcements / notices | ? | ? | ? | [**C**][x-notice] | ? | ? | Y |  |
| Widgets / sidebar blocks | ? | ? | [**C**][n-widgets] | ? | [**C**][i-512] | ? | Y |  |
| Importers from other forums | ? | ? | ? | [**C**][x-imp] | ? | ? | P | batched web steps |
| Data export / erasure (GDPR) | **C** [1][d-export] [2][d-anon] | [**B**][f-gdpr] | **C** [1][n-data] [2][n-delete] | ? | ? | ? | Y |  |
| Scheduled task runner | ? | **C** [1][f-sched] [2][f-queue] | ? | [**C**][x-cron] | ? | ? | Y | XF model: page-load triggered, real cron optional |
| Ads / paid memberships | [**B**][d-plugins] | ? | ? | [**C**][x-hys3] | **C** [1][i-512] [2][i-docs] | ? | P | payment gateways; out of scope |

### API and integrations

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| REST API with keys | [**C**][d-api] | [**C**][f-rest] | [**C**][n-api] | [**C**][x-rest] | [**C**][i-512] | [**C**][a-r20] | Y | token table, same permission checks |
| Outgoing webhooks | [**C**][d-hook] | [**E**][f-xhook] | ? | [**C**][x-hys3] | [**C**][i-512] | ? | P | inline HTTP with short timeout |
| OAuth2 / OIDC provider | [**C**][d-idp] | [**B**][f-oauth-provider] | ? | [**C**][x-aoauth] | ? | ? | Y | security-sensitive |
| MCP server for AI assistants | [**C**][d-r9] | [**B**][f-mcp] | ? | ? | ? | [**C**][a-r20] | P | HTTP transport possible; low priority |
| Chat-tool notifications / Zapier | [**B**][d-plugins] | [**E**][f-xhook] | ? | [**C**][x-hys3] | [**C**][i-docs] | [**E**][a-xslack] | Y | webhook POST |
| ActivityPub federation | ? | ? | **C** [1][n-ap] [2][n-r17] | ? | ? | ? | N | needs reliable background delivery |

### SEO

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| XML sitemap | [**C**][d-sitemap] | [**E**][f-xsitemap] | [**C**][n-sitemap] | [**C**][x-seo] | ? | ? | Y | generate on request, cache |
| Friendly URLs / permalinks | ? | ? | ? | [**C**][x-furl] | ? | [**C**][a-seo] | Y | mod_rewrite |
| RSS/Atom feeds | [**C**][d-rss] | ? | [**C**][n-feeds] | ? | ? | ? | Y |  |
| robots / meta / crawler controls | [**C**][d-robots] | ? | [**C**][n-r17] | [**C**][x-seo] | ? | [**C**][a-seo] | Y |  |
| Structured data (JSON-LD) | ? | ? | ? | ? | [**C**][i-512] | [**C**][a-rel] | Y | DiscussionForumPosting |
| llms.txt | [**C**][d-llms] | ? | ? | ? | ? | ? | Y |  |

### Accessibility, mobile, PWA

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Responsive mobile layout | [**C**][d-manifest] | [**C**][f-log] | [**C**][n-readme] | [**C**][x-pwa] | [**C**][i-512] | ? | Y |  |
| Installable PWA (manifest) | [**C**][d-manifest] | [**C**][f-log] | ? | [**C**][x-pwa] | [**C**][i-512] | ? | Y | manifest + tiny service worker |
| Dark mode | [**C**][d-dark] | [**C**][f-log] | ? | [**C**][x-hys3] | ? | [**C**][a-dark] | Y | prefers-color-scheme |
| Accessibility work (ARIA, contrast, keyboard) | [**C**][d-r7] | [**C**][f-log] | ? | ? | ? | ? | Y | semantic HTML is cheap in server-rendered pages |
| AI image alt text | [**E**][d-r7] | ? | ? | ? | ? | ? | P | plain manual alt text is the Y part |

### Internationalisation

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Translatable UI | [**C**][d-loc] | [**C**][f-lang] | [**C**][n-lang] | [**C**][x-lang] | [**C**][i-512] | [**C**][a-i18n] | Y | PHP phrase arrays |
| User content translation | [**C**][d-cloc] | ? | ? | ? | ? | [**C**][a-rel] | P | external API |

### Authentication and SSO

| Feature | Discourse | Flarum | NodeBB | XenForo | Invision | Answer | Shared PHP? | How / caveat |
|---|---|---|---|---|---|---|---|---|
| Social / OAuth login | [**B**][d-plugins] | [**E**][f-xoauth] | [**E**][n-xsso] | **C** [1][x-conn] [2][x-hys3] | ? | **E** [1][a-xgoogle] [2][a-xoauth] | Y | authorization-code flow over curl |
| External SSO (site is the identity source) | [**C**][d-sso] | ? | [**E**][n-xsso] | ? | ? | **E** [1][a-xoauth] [2][a-xldap] | Y |  |
| TOTP two-factor | [**C**][d-tfa] | [**E**][f-x2fa] | [**B**][n-xtfa] | [**C**][x-sec] | [**C**][i-512] | ? | Y | ~50 lines of PHP |
| Passkeys / WebAuthn | [**C**][d-passkey] | ? | [**B**][n-xtfa] | [**C**][x-hys2] | ? | ? | Y | needs openssl/sodium; NodeBB's is as a 2nd factor |
| Invites / invite-only | [**C**][d-invite] | ? | **C** [1][n-invite] [2][n-def] | ? | [**C**][i-docs] | ? | Y |  |
| Admin approval of registrations | [**C**][d-approve] | ? | [**C**][n-def] | [**C**][x-spam] | ? | ? | Y |  |
| Login-required / private board | [**C**][d-private] | ? | ? | ? | ? | [**C**][a-private] | Y |  |
| Brute-force lockout | ? | ? | [**C**][n-def] | [**C**][x-sec] | ? | ? | Y |  |

## Table stakes (most of the five full forum platforms have these; all feasible on shared PHP)

Based on verified marks; extensions count.

1. **Reading:** unread tracking, latest/new lists, tags, responsive layout.
2. **Posting:** rich text or Markdown/BBCode, drafts (verified on only three of the five), image/file attachments, polls, @mentions, link embeds.
3. **Engagement:** thread watching with email, in-app notification centre, reactions/likes, private messages, ignore/block, badges or reputation.
4. **Moderation:** report button with a queue, approval of new users' posts, suspend/ban with expiry, move/merge/split, lock/pin, CAPTCHA and an external spam check, staff action log.
5. **Auth:** social/OAuth login, TOTP two-factor.
6. **Admin/platform:** themes with dark mode, plugin hooks, REST API, outgoing webhooks, translatable UI, sitemap.
7. **Also widespread:** accepted-answer/Q&A mode, digest email, web push and installable PWA.

## Fast-moving but not yet table stakes

Passkeys, AI features and MCP (Discourse, Flarum, Answer), federation (NodeBB).

## Design notes for a no-cron, shared-host forum

- Run periodic work lazily on page requests, as [XenForo does by default][x-cron], with real cron as an option. Take a DB lock, cap the batch, and flush the response first where the server allows.
- Keep mail in a small MySQL queue drained the same way; shared hosts commonly limit send rates.
- Check expiry (bans, slow mode, scheduled publish) at read time instead of with a job.
- Use short polling for "new replies" notices; skip websockets.
- Skip: ActivityPub, video transcoding, external search engines, chat, inbound email.


<!-- sources -->
[a-accept]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L465
[a-badge]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L351
[a-bm]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L1710
[a-css]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L2282
[a-dark]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L1606
[a-draft]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L1590
[a-flag]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L556
[a-i18n]: https://github.com/apache/answer/tree/main/i18n
[a-merge]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L1087
[a-priv]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L78
[a-private]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L1813
[a-r20]: https://github.com/apache/answer/releases/tag/v2.0.0
[a-readme]: https://github.com/apache/answer/blob/main/README.md
[a-rel]: https://github.com/apache/answer/releases/tag/v2.0.4
[a-review]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L287
[a-seo]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L2258
[a-smtp]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L1881
[a-suspend]: https://github.com/apache/answer/blob/main/i18n/en_US.yaml#L302
[a-xakis]: https://github.com/apache/answer-plugins/tree/main/reviewer-akismet
[a-xcap]: https://github.com/apache/answer-plugins/tree/main/captcha-basic
[a-xembed]: https://github.com/apache/answer-plugins/tree/main/embed-basic
[a-xgoogle]: https://github.com/apache/answer-plugins/tree/main/connector-google
[a-xldap]: https://github.com/apache/answer-plugins/tree/main/connector-ldap
[a-xmeili]: https://github.com/apache/answer-plugins/tree/main/search-meilisearch
[a-xoauth]: https://github.com/apache/answer-plugins/tree/main/connector-basic
[a-xslack]: https://github.com/apache/answer-plugins/tree/main/notification-slack
[d-alert]: https://github.com/discourse/discourse/blob/main/app/services/post_alerter.rb
[d-anon]: https://github.com/discourse/discourse/blob/main/app/services/user_anonymizer.rb
[d-api]: https://github.com/discourse/discourse/blob/main/app/models/api_key.rb
[d-approve]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L683
[d-backup]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3809
[d-badge]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L449
[d-bm]: https://github.com/discourse/discourse/blob/main/app/models/bookmark.rb
[d-captcha]: https://github.com/discourse/discourse/blob/main/plugins/discourse-captcha
[d-chat]: https://github.com/discourse/discourse/blob/main/plugins/chat
[d-cloc]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L1990
[d-dark]: https://github.com/discourse/discourse/blob/main/config/locales/client.en.yml#L2051
[d-digest]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L4389
[d-drafts]: https://github.com/discourse/discourse/blob/main/app/models/draft.rb
[d-export]: https://github.com/discourse/discourse/blob/main/app/controllers/export_csv_controller.rb
[d-grav]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L1289
[d-group]: https://github.com/discourse/discourse/blob/main/app/models/group.rb
[d-hook]: https://github.com/discourse/discourse/blob/main/app/models/web_hook.rb
[d-idp]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L972
[d-ignore]: https://github.com/discourse/discourse/blob/main/app/models/ignored_user.rb
[d-imgopt]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2854
[d-invite]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L687
[d-ip]: https://github.com/discourse/discourse/blob/main/app/models/screened_ip_address.rb
[d-keys]: https://github.com/discourse/discourse/blob/main/config/locales/client.en.yml#L6422
[d-lists]: https://github.com/discourse/discourse/blob/main/lib/topic_query.rb
[d-llms]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3275
[d-loc]: https://github.com/discourse/discourse/blob/main/config/locales
[d-log]: https://github.com/discourse/discourse/blob/main/app/models/user_history.rb
[d-mailin]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2359
[d-manifest]: https://github.com/discourse/discourse/blob/main/app/controllers/metadata_controller.rb
[d-mention]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L1605
[d-mlist]: https://github.com/discourse/discourse/blob/main/config/locales/client.en.yml#L2087
[d-mover]: https://github.com/discourse/discourse/blob/main/app/models/post_mover.rb
[d-onebox]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3350
[d-passkey]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L742
[d-plugins]: https://github.com/discourse/discourse/blob/main/plugins
[d-poll]: https://github.com/discourse/discourse/blob/main/plugins/poll
[d-private]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L678
[d-profile]: https://github.com/discourse/discourse/blob/main/app/models/user_profile.rb
[d-push]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L495
[d-queue]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L1814
[d-r11]: https://releases.discourse.org/changelog/v2026.11.0
[d-r12]: https://releases.discourse.org/changelog/v2026.12.0
[d-r7]: https://releases.discourse.org/changelog/v2026.7.0
[d-r9]: https://releases.discourse.org/changelog/v2026.9.0
[d-rate]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3483
[d-react]: https://github.com/discourse/discourse/blob/main/plugins/discourse-reactions
[d-readme]: https://github.com/discourse/discourse/blob/main/README.md
[d-rel]: https://releases.discourse.org/
[d-replymail]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2324
[d-rev]: https://github.com/discourse/discourse/blob/main/app/models/post_revision.rb
[d-review]: https://github.com/discourse/discourse/blob/main/app/models/reviewable.rb
[d-robots]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3168
[d-rss]: https://github.com/discourse/discourse/blob/main/app/views/list/list.rss.erb
[d-search]: https://github.com/discourse/discourse/blob/main/lib/search.rb
[d-semail]: https://github.com/discourse/discourse/blob/main/app/models/screened_email.rb
[d-silence]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3394
[d-sitemap]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L546
[d-solved]: https://github.com/discourse/discourse/blob/main/plugins/discourse-solved
[d-sso]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L913
[d-status]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L1325
[d-tags]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L4698
[d-tfa]: https://github.com/discourse/discourse/blob/main/app/models/user_second_factor.rb
[d-theme]: https://github.com/discourse/discourse/blob/main/app/models/theme.rb
[d-timers]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2931
[d-trust]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L3038
[d-unread]: https://github.com/discourse/discourse/blob/main/app/models/topic_user.rb
[d-unsub]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2410
[d-up]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2609
[d-userdir]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L1189
[d-watch]: https://github.com/discourse/discourse/blob/main/config/locales/client.en.yml#L1584
[d-wiki]: https://github.com/discourse/discourse/blob/main/config/site_settings.yml#L2939
[d-words]: https://github.com/discourse/discourse/blob/main/app/models/watched_word.rb
[f-akismet]: https://github.com/flarum/framework/tree/2.x/extensions/akismet
[f-approval]: https://github.com/flarum/framework/tree/2.x/extensions/approval
[f-audit]: https://github.com/flarum/framework/tree/2.x/extensions/audit
[f-bbcode]: https://github.com/flarum/framework/tree/2.x/extensions/bbcode
[f-bundle]: https://github.com/flarum/flarum/blob/2.x/composer.json
[f-ext]: https://github.com/flarum/docs/blob/main/docs/extensions.md
[f-flags]: https://github.com/flarum/framework/tree/2.x/extensions/flags
[f-gdpr]: https://github.com/flarum/framework/tree/2.x/extensions/gdpr
[f-inst]: https://github.com/flarum/docs/blob/main/docs/install.md
[f-lang]: https://github.com/flarum/docs/blob/main/docs/languages.md
[f-likes]: https://github.com/flarum/framework/tree/2.x/extensions/likes
[f-lock]: https://github.com/flarum/framework/tree/2.x/extensions/lock
[f-log]: https://github.com/flarum/framework/blob/2.x/CHANGELOG.md
[f-mail]: https://github.com/flarum/docs/blob/main/docs/mail.md
[f-markdown]: https://github.com/flarum/framework/tree/2.x/extensions/markdown
[f-mcp]: https://github.com/flarum/framework/tree/2.x/extensions/mcp
[f-mentions]: https://github.com/flarum/framework/tree/2.x/extensions/mentions
[f-messages]: https://github.com/flarum/framework/tree/2.x/extensions/messages
[f-oauth-provider]: https://github.com/flarum/framework/tree/2.x/extensions/oauth-provider
[f-package-manager]: https://github.com/flarum/framework/tree/2.x/extensions/package-manager
[f-queue]: https://github.com/flarum/docs/blob/main/docs/queue.md
[f-realtime]: https://github.com/flarum/framework/tree/2.x/extensions/realtime
[f-rel]: https://github.com/flarum/framework/releases/tag/v2.1.2
[f-rest]: https://github.com/flarum/docs/blob/main/docs/rest-api.md
[f-sched]: https://github.com/flarum/docs/blob/main/docs/scheduler.md
[f-statistics]: https://github.com/flarum/framework/tree/2.x/extensions/statistics
[f-sticky]: https://github.com/flarum/framework/tree/2.x/extensions/sticky
[f-subscriptions]: https://github.com/flarum/framework/tree/2.x/extensions/subscriptions
[f-suspend]: https://github.com/flarum/framework/tree/2.x/extensions/suspend
[f-tags]: https://github.com/flarum/framework/tree/2.x/extensions/tags
[f-themes]: https://github.com/flarum/docs/blob/main/docs/themes.md
[f-x2fa]: https://github.com/imorland/flarum-ext-twofactor
[f-xantispam]: https://github.com/FriendsOfFlarum/anti-spam
[f-xbanip]: https://github.com/FriendsOfFlarum/ban-ips
[f-xbest]: https://github.com/FriendsOfFlarum/best-answer
[f-xbio]: https://github.com/FriendsOfFlarum/user-bio
[f-xdrafts]: https://github.com/FriendsOfFlarum/drafts
[f-xfields]: https://github.com/FriendsOfFlarum/masquerade
[f-xftags]: https://github.com/FriendsOfFlarum/follow-tags
[f-xgame]: https://github.com/FriendsOfFlarum/gamification
[f-xhook]: https://github.com/FriendsOfFlarum/webhooks
[f-xignore]: https://github.com/FriendsOfFlarum/ignore-users
[f-xmerge]: https://github.com/FriendsOfFlarum/merge-discussions
[f-xoauth]: https://github.com/FriendsOfFlarum/oauth
[f-xpoll]: https://github.com/FriendsOfFlarum/polls
[f-xrecaptcha]: https://github.com/FriendsOfFlarum/recaptcha
[f-xsitemap]: https://github.com/FriendsOfFlarum/sitemap
[f-xsplit]: https://github.com/FriendsOfFlarum/split
[f-xup]: https://github.com/FriendsOfFlarum/upload
[i-512]: https://web.archive.org/web/20261223094055/https://invisioncommunity.com/release-notes-v5/512-r60/
[i-docs]: https://web.archive.org/web/20261109102418/https://invisioncommunity.com/docs/
[i-news]: https://web.archive.org/web/20261224070559/https://invisioncommunity.com/news/
[i-rel]: https://web.archive.org/web/20261223094055/https://invisioncommunity.com/release-notes-v5/
[n-ap]: https://docs.nodebb.org/activitypub/
[n-api]: https://github.com/NodeBB/NodeBB/blob/master/src/routes/write/index.js
[n-bans]: https://github.com/NodeBB/NodeBB/blob/master/src/user/bans.js
[n-blacklist]: https://github.com/NodeBB/NodeBB/blob/master/src/meta/blacklist.js
[n-blocks]: https://github.com/NodeBB/NodeBB/blob/master/src/user/blocks.js
[n-bm]: https://github.com/NodeBB/NodeBB/blob/master/src/posts/bookmarks.js
[n-chat]: https://github.com/NodeBB/NodeBB/blob/master/src/messaging/index.js
[n-data]: https://github.com/NodeBB/NodeBB/blob/master/src/user/data.js
[n-def]: https://github.com/NodeBB/NodeBB/blob/master/install/data/defaults.json
[n-delete]: https://github.com/NodeBB/NodeBB/blob/master/src/user/delete.js
[n-diffs]: https://github.com/NodeBB/NodeBB/blob/master/src/posts/diffs.js
[n-digest]: https://github.com/NodeBB/NodeBB/blob/master/src/user/digest.js
[n-events]: https://github.com/NodeBB/NodeBB/blob/master/src/events.js
[n-feeds]: https://github.com/NodeBB/NodeBB/blob/master/src/routes/feeds.js
[n-flags]: https://github.com/NodeBB/NodeBB/blob/master/src/flags.js
[n-follow]: https://github.com/NodeBB/NodeBB/blob/master/src/topics/follow.js
[n-fork]: https://github.com/NodeBB/NodeBB/blob/master/src/topics/fork.js
[n-groups]: https://github.com/NodeBB/NodeBB/blob/master/src/groups/index.js
[n-invite]: https://github.com/NodeBB/NodeBB/blob/master/src/user/invite.js
[n-lang]: https://github.com/NodeBB/NodeBB/tree/master/public/language
[n-lmod]: https://github.com/NodeBB/NodeBB/blob/master/public/language/en-GB/modules.json
[n-ltopic]: https://github.com/NodeBB/NodeBB/blob/master/public/language/en-GB/topic.json
[n-merge]: https://github.com/NodeBB/NodeBB/blob/master/src/topics/merge.js
[n-notif]: https://github.com/NodeBB/NodeBB/blob/master/src/notifications.js
[n-pkg]: https://github.com/NodeBB/NodeBB/blob/master/install/package.json
[n-queue]: https://github.com/NodeBB/NodeBB/blob/master/src/posts/queue.js
[n-r17]: https://github.com/NodeBB/NodeBB/releases/tag/v4.17.0
[n-readme]: https://github.com/NodeBB/NodeBB/blob/master/README.md
[n-rel]: https://github.com/NodeBB/NodeBB/releases/tag/v4.17.4
[n-rewards]: https://github.com/NodeBB/NodeBB/blob/master/src/rewards/index.js
[n-sched]: https://github.com/NodeBB/NodeBB/blob/master/src/topics/scheduled.js
[n-sitemap]: https://github.com/NodeBB/NodeBB/blob/master/src/sitemap.js
[n-tags]: https://github.com/NodeBB/NodeBB/blob/master/src/meta/tags.js
[n-themes]: https://github.com/NodeBB/NodeBB/blob/master/src/meta/themes.js
[n-widgets]: https://github.com/NodeBB/NodeBB/blob/master/src/widgets/index.js
[n-xpoll]: https://github.com/NodeBB/nodebb-plugin-poll
[n-xpush]: https://github.com/NodeBB/nodebb-plugin-web-push
[n-xqa]: https://github.com/NodeBB/nodebb-plugin-question-and-answer
[n-xspam]: https://github.com/akhoury/nodebb-plugin-spam-be-gone
[n-xsso]: https://github.com/NodeBB/nodebb-plugin-sso-oauth2-multiple
[n-xtfa]: https://github.com/NodeBB/nodebb-plugin-2factor
[x-aalerts]: https://docs.xenforo.com/api/alerts
[x-aconv]: https://docs.xenforo.com/api/conversations
[x-addons]: https://docs.xenforo.com/manual/configuration/add-ons
[x-amove]: https://docs.xenforo.com/api/post-threads-id-move
[x-aoauth]: https://docs.xenforo.com/api/o-auth-2
[x-apoll]: https://docs.xenforo.com/api/schemas/poll
[x-aprofpost]: https://docs.xenforo.com/api/profile-posts
[x-aread]: https://docs.xenforo.com/api/post-forums-id-mark-read
[x-asearch]: https://docs.xenforo.com/api/post-search
[x-asolve]: https://docs.xenforo.com/api/post-posts-id-mark-solution
[x-attach]: https://docs.xenforo.com/manual/content/embeds/attachments
[x-ban]: https://docs.xenforo.com/manual/users/discipline/banning
[x-batch]: https://docs.xenforo.com/manual/forums/threads
[x-bb]: https://docs.xenforo.com/manual/content/bbcode
[x-censor]: https://docs.xenforo.com/manual/content/censoring
[x-clean]: https://docs.xenforo.com/manual/configuration/spam/spam-cleaner
[x-conn]: https://docs.xenforo.com/manual/configuration/connected-accounts/google
[x-cron]: https://docs.xenforo.com/manual/common-concepts/cron
[x-digest]: https://docs.xenforo.com/manual/communication/activity-summary
[x-disc]: https://docs.xenforo.com/manual/users/discipline/discouragement
[x-es]: https://docs.xenforo.com/manual/official-addons/enhanced-search
[x-fields]: https://docs.xenforo.com/manual/users/user-fields
[x-furl]: https://docs.xenforo.com/manual/configuration/options-list/friendly-urls
[x-hys1]: https://xenforo.com/community/forums/have-you-seen/
[x-hys2]: https://xenforo.com/community/forums/have-you-seen/page-2
[x-hys3]: https://xenforo.com/community/forums/have-you-seen/page-3
[x-imp]: https://docs.xenforo.com/manual/importing/overview
[x-inst]: https://docs.xenforo.com/manual/installing-and-upgrading/install
[x-lang]: https://docs.xenforo.com/manual/appearance/ui-text/languages
[x-logs]: https://docs.xenforo.com/manual/maintenance/logs
[x-mail]: https://docs.xenforo.com/manual/configuration/options-list/email
[x-media]: https://docs.xenforo.com/manual/content/embeds/bbcode-media-sites
[x-mention]: https://xenforo.com/community/threads/mention-autocomplete-doesnt-work-in-some-cases-where-the-username-contains-an-character.170626/
[x-notice]: https://docs.xenforo.com/manual/communication/notices
[x-perm]: https://docs.xenforo.com/manual/access-privileges/permissions
[x-promo]: https://docs.xenforo.com/manual/access-privileges/promotions
[x-pwa]: https://docs.xenforo.com/manual/configuration/pwa
[x-react]: https://docs.xenforo.com/manual/content/attributes/reactions
[x-rest]: https://docs.xenforo.com/manual/reference/rest-api
[x-sec]: https://docs.xenforo.com/manual/users/user-security
[x-seo]: https://docs.xenforo.com/manual/configuration/options-list/seo
[x-spam]: https://docs.xenforo.com/manual/configuration/spam
[x-sthread]: https://docs.xenforo.com/api/schemas/thread
[x-style]: https://docs.xenforo.com/manual/appearance/theming/styles
[x-suser]: https://docs.xenforo.com/api/schemas/user
[x-tags]: https://docs.xenforo.com/manual/content/attributes/tags
[x-trophy]: https://docs.xenforo.com/manual/users/gamification/user-trophies
[x-types]: https://docs.xenforo.com/manual/forums/types/available
[x-upg]: https://docs.xenforo.com/manual/installing-and-upgrading/upgrade
[x-vote]: https://docs.xenforo.com/manual/content/attributes/content-voting
[x-warn]: https://docs.xenforo.com/manual/users/discipline/warnings
