# Classic free/open-source forum software: feature research

Compiled 2027-01-01 for the RetroBB gap analysis.

## Method and limits
- phpBB, MyBB and SMF features were checked against shallow clones of the release tags
  [phpBB release-3.3.20](https://github.com/phpbb/phpbb/tree/release-3.3.20),
  [MyBB mybb_1841](https://github.com/mybb/mybb/tree/mybb_1841),
  [SMF v2.1.8](https://github.com/SimpleMachines/SMF/tree/v2.1.8). Every matrix link is a file confirmed to exist in that tree.
- A link shows where the feature lives (module or page); not every behaviour behind it was read line by line, and nothing was installed or run.
- ❌ means not found in core source (module lists, schema, settings and text search). Plugins and mods are not counted.
- phpbb.com, simplemachines.org and punbb.informer.com returned HTTP 403 (bot challenge), and web search was unavailable (invalid API key). No claim here rests on those sites' pages.

## Project status

| Project | Latest stable | Next version | Licence / stack | Status |
|---|---|---|---|---|
| phpBB | 3.3.20, security release ([versions.json](https://version.phpbb.com/phpbb/versions.json); tag dated 2026-12-12) | 4.0.0-a2, alpha, 2026-04-27 ([tag](https://github.com/phpbb/phpbb/tree/release-4.0.0-a2)) | GPL-2.0, PHP 7.2+ (4.0: PHP 8.2+) | Active |
| MyBB | 1.8.41, 2026-09-16 ([blog](https://blog.mybb.com/2026/09/16/mybb-1-8-41-released-security-maintenance-release/)) | 1.9 unreleased, reports itself as 1.9.0-alpha ([blog, 2025-12](https://blog.mybb.com/2025/12/22/warm-up-to-mybb-1-9/); [dev-1.9](https://github.com/mybb/mybb/tree/dev-1.9), commits to 2026-12-29) | LGPL-3.0, PHP (1.9: 8.2+) | Active |
| SMF | 2.1.8, 2026-10-11 ([releases](https://github.com/SimpleMachines/SMF/releases)) | 3.0 alpha 4 (commit 2025-08-24); [release-3.0](https://github.com/SimpleMachines/SMF/tree/release-3.0) requires PHP 8.4+ | BSD-3-Clause, PHP + MySQL/PostgreSQL | Active |

### Direction of the next versions
- phpBB 4.0 ([changelog](https://github.com/phpbb/phpbb/blob/release-4.0.0-a2/phpBB/docs/CHANGELOG.html)): web push notifications, @mentions, pluggable file storage including remote filesystems. Alpha; do not treat as shipped.
- MyBB 1.9 ([blog](https://blog.mybb.com/2025/12/22/warm-up-to-mybb-1-9/)): Twig templates and file-based theme packages, new CLI/web installer and upgrader, avatar and PM suspension, warnings that require acknowledgement, vector smilies, group legend.
- SMF 3.0: alpha; feature set not surveyed.

## Other PHP (and adjacent) forums

| Project | State at 2027-01-01 | Notes for RetroBB |
|---|---|---|
| [FluxBB](https://github.com/fluxbb/fluxbb) | 1.5.11 tag (2018-12-31); last commit 2021-05-11. fluxbb.org did not resolve from this machine. The rewrite [fluxbb/core](https://github.com/fluxbb/core) is archived. | Effectively unmaintained. Deliberately minimal feature set. |
| [FluxBB_by_Visman](https://github.com/MioVisman/FluxBB_by_Visman) | 1.5.11.87 release (2025-04-26); pushes to 2026-10 | Maintained FluxBB fork. |
| [ForkBB](https://github.com/forkbb/forkbb) | Readme says rev.102 Beta; commit 2026-12-28. PHP 8.2+, MySQL/SQLite/PostgreSQL | The live FluxBB successor, built on the Visman fork, shared-hosting install documented. Source tree has [models](https://github.com/forkbb/forkbb/tree/master/app/Models) for attachments, bookmarks, drafts, polls, PMs, reactions, subscriptions, censorship, and [admin pages](https://github.com/forkbb/forkbb/tree/master/app/Models/Pages/Admin) for anti-spam, bans, extensions, logs, uploads, providers (OAuth); also feeds, premoderation and sitemap pages. Closest light-weight peer to RetroBB. |
| [PunBB](https://github.com/punbb/punbb) | Upstream last commit 2017-01-12 | Dormant. [MioVisman/punbb](https://github.com/MioVisman/punbb) is a fork requiring PHP 5.3.7+. |
| [miniBB](https://www.minibb.com/) | 3.8 ([download page](https://www.minibb.com/download.html), files dated 2026-11) | Maintained, very minimal. Per its [features page](https://www.minibb.com/features.html), attachments, polls and PMs are paid add-ons; member list, who's online, preview, smilies and censor are free add-ons. Download page calls it open source; attribution removal is a paid licence. |
| [Phorum](https://github.com/Phorum/Core) | v6.0.6, 2026-08-16; PHP 8.2+ | Recently modernised old-school PHP forum. Bundled [mods](https://github.com/Phorum/Core/tree/v6.0.6/mods): announcements, bbcode, smileys, SMTP mail, spam hurdles, username restrictions. |
| [ElkArte](https://github.com/elkarte/Elkarte) | 1.1.9 (2023-02); 2.0.0-beta.1 (2026-07-14); commits 2026-12 | SMF-derived, BSD-3; active but stable release is old. |
| [my little forum](https://github.com/My-Little-Forum/mylittleforum) | 20260208.1 (2026-02-08); pushes 2026-12 | PHP+MySQL classic threaded (tree) view; GPL-3.0; small feature set. |
| [FeatherBB](https://github.com/featherbb/featherbb), [Luna/ModernBB](https://github.com/GetLuna/Luna) | Last releases 2019 and 2020 | Dead. |
| [Misago](https://github.com/rafalp/Misago) | 0.39.6 (2026-06-19); 0.40 in progress ([project forum](https://misago-project.org/)) | Maintained and open source (GPL-2.0), but Python/Django and a modern design, not PHP and not a cheap-shared-hosting or early-2000s comparison. |
| Vanilla | **Open source edition effectively gone.** `github.com/vanilla/vanilla` returns 404 (checked 2027-01-01); [vanilla/addons](https://github.com/vanilla/addons) is archived; vanillaforums.org redirects to the commercial [Higher Logic Vanilla](https://www.higherlogic.com/vanilla/). When the repo was removed was not established. [Wikipedia](https://en.wikipedia.org/wiki/Vanilla_Forums) still calls the OSS line maintained, which is stale. | Do not use as a comparison target. |

## Table stakes: shipped in core by all three

- **Posting and content:** Quote a post; Quick reply box on topic page; Preview before posting; Saved drafts; Attachments (type/size limits, quotas); Polls; Signatures; BBCode toolbar and smilies; Smilies management; Topic/post icons; Word censor; "Last edited by" / edit reason and edit time limit.
- **Tracking, notifications and discovery:** Topic subscriptions with e-mail; Forum/board subscriptions; Unread / new-since-last-visit views; Mark forums read; Active / recent topics view; Search; RSS/Atom feeds; Who's online; Birthdays on index; Printable topic view.
- **Members, profiles and social:** Private messages; Friends/buddies and ignore list; Member list; Avatars; Custom profile fields; Ranks / titles by post count; Per-user timezone, style, language.
- **Forum structure, groups and permissions:** Categories and sub-forums; Link/redirect forums; User groups, multiple membership, permissions; Group leaders and join requests; Per-forum moderators; Granular admin permissions.
- **Moderation:** Lock, sticky, move, merge, split; Soft delete / recycle bin; Report post to moderators; Approval (moderation) queue; Warnings; Moderator control panel; Moderator log; Prune old topics/members.
- **Anti-abuse and account security:** Ban by user, e-mail, IP (timed); Reserved/disallowed usernames; IP lookup tools; Flood control; CAPTCHA; Q&A registration challenge; E-mail activation / admin approval; COPPA / age gate; Password reset by e-mail; Search-bot detection.
- **Administration and operations:** Board offline / maintenance mode; Mass e-mail to members/groups; Maintenance: recount/resync, repair, optimise; Scheduled tasks without real cron; Admin log; Install/switch themes; Language packs; Plugins/extensions manager.

## Feature matrix

### Posting and content

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Quote a post | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [newreply.php](https://github.com/mybb/mybb/blob/mybb_1841/newreply.php) | ✅ [Post.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Post.php) | **yes** |
| Multi-quote (pick several posts, then reply) | ❌ | ✅ [newreply.php](https://github.com/mybb/mybb/blob/mybb_1841/newreply.php) | ❌ |  |
| Quick reply box on topic page | ✅ [viewtopic.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/viewtopic.php) | ✅ [showthread.php](https://github.com/mybb/mybb/blob/mybb_1841/showthread.php) | ✅ [Display.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Display.php) | **yes** |
| Preview before posting | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [newreply.php](https://github.com/mybb/mybb/blob/mybb_1841/newreply.php) | ✅ [Post.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Post.php) | **yes** |
| Saved drafts | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [newreply.php](https://github.com/mybb/mybb/blob/mybb_1841/newreply.php) | ✅ [Drafts.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Drafts.php) (with autosave) | **yes** |
| Attachments (type/size limits, quotas) | ✅ [acp_attachments.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_attachments.php) | ✅ [attachment_types.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/attachment_types.php) | ✅ [ManageAttachments.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageAttachments.php) | **yes** |
| Polls | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [polls.php](https://github.com/mybb/mybb/blob/mybb_1841/polls.php) | ✅ [Poll.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Poll.php) | **yes** |
| Signatures | ✅ [ucp_profile.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_profile.php) | ✅ [usercp.php](https://github.com/mybb/mybb/blob/mybb_1841/usercp.php) | ✅ [Profile-Modify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Modify.php) | **yes** |
| BBCode toolbar and smilies | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [functions.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/functions.php) | ✅ [Subs-Editor.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Subs-Editor.php) (SCEditor) | **yes** |
| Admin-defined custom BBCode | ✅ [acp_bbcodes.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_bbcodes.php) | ✅ [mycode.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/mycode.php) | ❌ |  |
| Smilies management | ✅ [acp_icons.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_icons.php) | ✅ [smilies.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/smilies.php) | ✅ [ManageSmileys.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageSmileys.php) | **yes** |
| Topic/post icons | ✅ [acp_icons.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_icons.php) | ✅ [post_icons.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/post_icons.php) | ✅ [ManageSmileys.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageSmileys.php) | **yes** |
| Topic prefixes | ❌ | ✅ [thread_prefixes.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/thread_prefixes.php) | ❌ |  |
| Announcements (dedicated type/page) | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) (announce + global) | ✅ [announcements.php](https://github.com/mybb/mybb/blob/mybb_1841/announcements.php) | ◐ [ManageNews.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageNews.php) (news items + e-mail "announce topic"; no announcement topic type) |  |
| Word censor | ✅ [acp_words.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_words.php) | ✅ [badwords.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/badwords.php) | ✅ [ManagePosts.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManagePosts.php) | **yes** |
| "Last edited by" / edit reason and edit time limit | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [editpost.php](https://github.com/mybb/mybb/blob/mybb_1841/editpost.php) | ✅ [Post.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Post.php) | **yes** |
| Auto-merge double posts | ❌ | ✅ [post.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/datahandlers/post.php) | ❌ |  |

### Tracking, notifications and discovery

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Topic subscriptions with e-mail | ✅ [email.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/phpbb/notification/method/email.php) | ✅ [post.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/datahandlers/post.php) | ✅ [CreatePost-Notify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/tasks/CreatePost-Notify.php) | **yes** |
| Forum/board subscriptions | ✅ [viewforum.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/viewforum.php) | ✅ [functions_user.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/functions_user.php) | ✅ [Notify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Notify.php) | **yes** |
| Daily/weekly e-mail digest | ❌ | ❌ | ✅ [ScheduledTasks.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ScheduledTasks.php) |  |
| Bookmarks separate from subscriptions | ✅ [viewtopic.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/viewtopic.php) | ❌ | ❌ |  |
| On-site notification centre | ✅ [ucp_notifications.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_notifications.php) | ❌ | ✅ [Subs-Notify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Subs-Notify.php) (alerts) |  |
| @mentions | ❌ | ❌ | ✅ [Mentions.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Mentions.php) |  |
| Unread / new-since-last-visit views | ✅ [search.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/search.php) | ✅ [search.php](https://github.com/mybb/mybb/blob/mybb_1841/search.php) | ✅ [Recent.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Recent.php) | **yes** |
| Mark forums read | ✅ [viewforum.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/viewforum.php) | ✅ [misc.php](https://github.com/mybb/mybb/blob/mybb_1841/misc.php) | ✅ [Subs-Boards.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Subs-Boards.php) | **yes** |
| Active / recent topics view | ✅ [search.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/search.php) | ✅ [search.php](https://github.com/mybb/mybb/blob/mybb_1841/search.php) | ✅ [Recent.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Recent.php) | **yes** |
| Unanswered topics view | ✅ [search.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/search.php) | ❌ | ❌ |  |
| Search | ✅ [search.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/search.php) | ✅ [search.php](https://github.com/mybb/mybb/blob/mybb_1841/search.php) | ✅ [Search.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Search.php) | **yes** |
| RSS/Atom feeds | ✅ [feed.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/feed.php) (Atom) | ✅ [syndication.php](https://github.com/mybb/mybb/blob/mybb_1841/syndication.php) | ✅ [News.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/News.php) | **yes** |
| Who's online | ✅ [viewonline.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/viewonline.php) | ✅ [online.php](https://github.com/mybb/mybb/blob/mybb_1841/online.php) | ✅ [Who.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Who.php) | **yes** |
| Birthdays on index | ✅ [index.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/index.php) | ✅ [index.php](https://github.com/mybb/mybb/blob/mybb_1841/index.php) | ✅ [BoardIndex.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/BoardIndex.php) | **yes** |
| Board statistics page | ❌ | ✅ [stats.php](https://github.com/mybb/mybb/blob/mybb_1841/stats.php) | ✅ [Stats.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Stats.php) |  |
| Calendar | ❌ | ✅ [calendar.php](https://github.com/mybb/mybb/blob/mybb_1841/calendar.php) | ✅ [Calendar.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Calendar.php) |  |
| Printable topic view | ✅ [viewtopic.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/viewtopic.php) | ✅ [printthread.php](https://github.com/mybb/mybb/blob/mybb_1841/printthread.php) | ✅ [Printpage.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Printpage.php) | **yes** |

### Members, profiles and social

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Private messages | ✅ [ucp_pm.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_pm.php) | ✅ [private.php](https://github.com/mybb/mybb/blob/mybb_1841/private.php) | ✅ [PersonalMessage.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/PersonalMessage.php) | **yes** |
| Friends/buddies and ignore list | ✅ [ucp_zebra.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_zebra.php) | ✅ [usercp.php](https://github.com/mybb/mybb/blob/mybb_1841/usercp.php) | ✅ [Profile-Modify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Modify.php) | **yes** |
| Member list | ✅ [memberlist.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/memberlist.php) | ✅ [memberlist.php](https://github.com/mybb/mybb/blob/mybb_1841/memberlist.php) | ✅ [Memberlist.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Memberlist.php) | **yes** |
| Staff/team page | ✅ [memberlist.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/memberlist.php) | ✅ [showteam.php](https://github.com/mybb/mybb/blob/mybb_1841/showteam.php) | ◐ [Groups.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Groups.php) (group listing only) |  |
| Avatars | ✅ [ucp_profile.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_profile.php) | ✅ [usercp.php](https://github.com/mybb/mybb/blob/mybb_1841/usercp.php) | ✅ [Profile-Modify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Modify.php) | **yes** |
| Custom profile fields | ✅ [acp_profile.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_profile.php) | ✅ [profile_fields.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/profile_fields.php) | ✅ [ManageSettings.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageSettings.php) | **yes** |
| Ranks / titles by post count | ✅ [acp_ranks.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_ranks.php) | ✅ [titles.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/user/titles.php) | ✅ [ManageMembergroups.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageMembergroups.php) (post groups) | **yes** |
| Per-user timezone, style, language | ✅ [ucp_prefs.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_prefs.php) | ✅ [usercp.php](https://github.com/mybb/mybb/blob/mybb_1841/usercp.php) | ✅ [Profile-Modify.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Modify.php) | **yes** |
| Reputation / likes | ❌ | ✅ [reputation.php](https://github.com/mybb/mybb/blob/mybb_1841/reputation.php) (reputation) | ✅ [Likes.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Likes.php) (likes) |  |
| Contact-the-admin form | ✅ [admin_form.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/phpbb/message/admin_form.php) | ✅ [contact.php](https://github.com/mybb/mybb/blob/mybb_1841/contact.php) | ❌ |  |
| E-mail another member via the board | ✅ [memberlist.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/memberlist.php) | ✅ [member.php](https://github.com/mybb/mybb/blob/mybb_1841/member.php) | ❌ |  |
| Self-service account deletion | ❌ | ❌ | ◐ [Profile-Actions.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Actions.php) (permission-gated) |  |
| Member data export | ❌ | ❌ | ✅ [Profile-Export.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Export.php) |  |

### Forum structure, groups and permissions

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Categories and sub-forums | ✅ [acp_forums.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_forums.php) | ✅ [management.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/forum/management.php) | ✅ [ManageBoards.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageBoards.php) | **yes** |
| Link/redirect forums | ✅ [acp_forums.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_forums.php) | ✅ [management.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/forum/management.php) | ✅ [ManageBoards.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageBoards.php) | **yes** |
| Forum password | ✅ [acp_forums.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_forums.php) | ✅ [management.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/forum/management.php) | ❌ |  |
| User groups, multiple membership, permissions | ✅ [acp_groups.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_groups.php) | ✅ [groups.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/user/groups.php) | ✅ [ManageMembergroups.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageMembergroups.php) | **yes** |
| Group leaders and join requests | ✅ [ucp_groups.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_groups.php) | ✅ [managegroup.php](https://github.com/mybb/mybb/blob/mybb_1841/managegroup.php) | ✅ [Groups.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Groups.php) | **yes** |
| Automatic group promotion | ◐ [acp_board.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_board.php) (new-member post limit group only) | ✅ [group_promotions.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/user/group_promotions.php) | ✅ [ManageMembergroups.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageMembergroups.php) (post groups) |  |
| Per-forum moderators | ✅ [acp_permissions.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_permissions.php) | ✅ [management.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/forum/management.php) | ✅ [ManageBoards.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageBoards.php) | **yes** |
| Granular admin permissions | ✅ [acp_permissions.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_permissions.php) | ✅ [admin_permissions.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/user/admin_permissions.php) | ✅ [ManagePermissions.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManagePermissions.php) | **yes** |

### Moderation

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Lock, sticky, move, merge, split | ✅ [mcp_main.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_main.php) | ✅ [moderation.php](https://github.com/mybb/mybb/blob/mybb_1841/moderation.php) | ✅ [SplitTopics.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/SplitTopics.php) | **yes** |
| Copy topic | ✅ [mcp_main.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_main.php) (fork) | ✅ [moderation.php](https://github.com/mybb/mybb/blob/mybb_1841/moderation.php) | ❌ |  |
| Soft delete / recycle bin | ✅ [content_visibility.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/phpbb/content_visibility.php) | ✅ [moderation.php](https://github.com/mybb/mybb/blob/mybb_1841/moderation.php) | ✅ [RemoveTopic.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/RemoveTopic.php) (recycle board) | **yes** |
| Report post to moderators | ✅ [report.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/report.php) | ✅ [report.php](https://github.com/mybb/mybb/blob/mybb_1841/report.php) | ✅ [ReportToMod.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ReportToMod.php) | **yes** |
| Approval (moderation) queue | ✅ [mcp_queue.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_queue.php) | ✅ [modcp.php](https://github.com/mybb/mybb/blob/mybb_1841/modcp.php) | ✅ [PostModeration.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/PostModeration.php) | **yes** |
| Warnings | ✅ [mcp_warn.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_warn.php) | ✅ [warnings.php](https://github.com/mybb/mybb/blob/mybb_1841/warnings.php) (points + levels) | ✅ [Profile-Actions.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-Actions.php) (watch/moderate/mute levels) | **yes** |
| Moderator notes on members | ✅ [mcp_notes.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_notes.php) | ✅ [modcp.php](https://github.com/mybb/mybb/blob/mybb_1841/modcp.php) | ◐ [ModerationCenter.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ModerationCenter.php) (shared moderator notepad; per-member history is warnings only) |  |
| Moderator control panel | ✅ [mcp.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/mcp.php) | ✅ [modcp.php](https://github.com/mybb/mybb/blob/mybb_1841/modcp.php) | ✅ [ModerationCenter.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ModerationCenter.php) | **yes** |
| Moderator log | ✅ [mcp_logs.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_logs.php) | ✅ [modlog.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/tools/modlog.php) | ✅ [Modlog.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Modlog.php) | **yes** |
| Scheduled (delayed) moderation | ❌ | ✅ [moderation.php](https://github.com/mybb/mybb/blob/mybb_1841/moderation.php) | ❌ |  |
| Prune old topics/members | ✅ [acp_prune.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_prune.php) | ✅ [userpruning.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/tasks/userpruning.php) | ✅ [ManageMaintenance.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageMaintenance.php) | **yes** |

### Anti-abuse and account security

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Ban by user, e-mail, IP (timed) | ✅ [acp_ban.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_ban.php) | ✅ [banning.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/banning.php) | ✅ [ManageBans.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageBans.php) | **yes** |
| Reserved/disallowed usernames | ✅ [acp_disallow.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_disallow.php) | ✅ [banning.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/banning.php) | ✅ [ManageRegistration.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageRegistration.php) | **yes** |
| IP lookup tools | ✅ [mcp_post.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/mcp/mcp_post.php) | ✅ [modcp.php](https://github.com/mybb/mybb/blob/mybb_1841/modcp.php) | ✅ [Profile-View.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Profile-View.php) | **yes** |
| Flood control | ✅ [posting.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/posting.php) | ✅ [post.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/datahandlers/post.php) | ✅ [Security.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Security.php) | **yes** |
| CAPTCHA | ✅ [acp_captcha.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_captcha.php) | ✅ [captcha.php](https://github.com/mybb/mybb/blob/mybb_1841/captcha.php) | ✅ [Register.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Register.php) | **yes** |
| Q&A registration challenge | ✅ [qa.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/phpbb/captcha/plugins/qa.php) | ✅ [questions.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/questions.php) | ✅ [ManageSettings.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageSettings.php) | **yes** |
| StopForumSpam built in | ❌ | ✅ [class_stopforumspamchecker.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/class_stopforumspamchecker.php) | ❌ |  |
| E-mail activation / admin approval | ✅ [ucp_register.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_register.php) | ✅ [member.php](https://github.com/mybb/mybb/blob/mybb_1841/member.php) | ✅ [Register.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Register.php) | **yes** |
| COPPA / age gate | ✅ [ucp_register.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/ucp/ucp_register.php) | ✅ [member.php](https://github.com/mybb/mybb/blob/mybb_1841/member.php) | ✅ [Register.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Register.php) | **yes** |
| Password reset by e-mail | ✅ [reset_password.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/phpbb/ucp/controller/reset_password.php) | ✅ [member.php](https://github.com/mybb/mybb/blob/mybb_1841/member.php) | ✅ [Reminder.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Reminder.php) | **yes** |
| Two-factor auth | ❌ | ◐ [preferences.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/home/preferences.php) (Admin CP only) | ✅ [Class-TOTP.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Class-TOTP.php) |  |
| OAuth / social login | ✅ [oauth.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/phpbb/auth/provider/oauth/oauth.php) | ❌ | ❌ |  |
| Search-bot detection | ✅ [acp_bots.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_bots.php) | ✅ [spiders.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/spiders.php) | ✅ [ManageSearchEngines.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageSearchEngines.php) | **yes** |

### Administration and operations

| Feature | phpBB 3.3.20 | MyBB 1.8.41 | SMF 2.1.8 | All 3 |
|---|---|---|---|---|
| Board offline / maintenance mode | ✅ [acp_board.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_board.php) | ✅ [global.php](https://github.com/mybb/mybb/blob/mybb_1841/global.php) | ✅ [ManageServer.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageServer.php) | **yes** |
| Mass e-mail to members/groups | ✅ [acp_email.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_email.php) | ✅ [mass_mail.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/user/mass_mail.php) | ✅ [ManageNews.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageNews.php) | **yes** |
| Database backup from Admin CP | ✅ [acp_database.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_database.php) (+ restore) | ✅ [backupdb.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/tools/backupdb.php) | ❌ |  |
| Maintenance: recount/resync, repair, optimise | ✅ [acp_main.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_main.php) | ✅ [recount_rebuild.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/tools/recount_rebuild.php) | ✅ [ManageMaintenance.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageMaintenance.php) | **yes** |
| Scheduled tasks without real cron | ✅ [cron.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/cron.php) | ✅ [task.php](https://github.com/mybb/mybb/blob/mybb_1841/task.php) | ✅ [ScheduledTasks.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ScheduledTasks.php) | **yes** |
| Admin log | ✅ [acp_logs.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_logs.php) | ✅ [adminlog.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/tools/adminlog.php) | ✅ [Modlog.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Modlog.php) | **yes** |
| Error log viewer | ✅ [acp_logs.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_logs.php) | ◐ [class_error.php](https://github.com/mybb/mybb/blob/mybb_1841/inc/class_error.php) (log to file/e-mail, no full viewer verified) | ✅ [ManageErrors.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageErrors.php) |  |
| Install/switch themes | ✅ [acp_styles.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_styles.php) | ✅ [themes.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/style/themes.php) | ✅ [Themes.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Themes.php) | **yes** |
| Edit templates/CSS in the browser | ❌ | ✅ [templates.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/style/templates.php) | ✅ [Themes.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Themes.php) |  |
| Language packs | ✅ [acp_language.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_language.php) | ✅ [languages.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/languages.php) | ✅ [ManageLanguages.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/ManageLanguages.php) | **yes** |
| Plugins/extensions manager | ✅ [acp_extensions.php](https://github.com/phpbb/phpbb/blob/release-3.3.20/phpBB/includes/acp/acp_extensions.php) | ✅ [plugins.php](https://github.com/mybb/mybb/blob/mybb_1841/admin/modules/config/plugins.php) | ✅ [Packages.php](https://github.com/SimpleMachines/SMF/blob/v2.1.8/Sources/Packages.php) | **yes** |

## Reading notes for the gap analysis
- **Near-universal but not all three, still expected by an early-2000s audience:** multi-quote (MyBB), custom BBCode (phpBB, MyBB), topic prefixes (MyBB), DB backup from the panel (phpBB, MyBB), in-browser template editing (MyBB, SMF), calendar and stats page (MyBB, SMF), reputation (MyBB), staff page (phpBB, MyBB), contact form and e-mail-member (phpBB, MyBB).
- **Newer than the era (low priority for a retro board):** @mentions, likes, web push, OAuth, 2FA (still worth having for admins on security grounds).
- **Shared-hosting fit:** all three run scheduled work from page hits (cron.php / task.php / ScheduledTasks.php), so e-mail queues, pruning and digests do not depend on a real cron.
- **No core XML sitemap** was found in any of the three.
- **No post revision history** module was found in any of the three (only "last edited" markers).
