# Forum visibility applies to every viewer, staff included

RetroBB decides whether a viewer may view a forum from the forum permission
matrix: one allow, block or inherit setting per forum, group and action,
resolved up the forum tree. There is no staff or super-admin bypass. A forum
the viewer may not view is a hidden forum: its URL and the URLs of its topics
return 404, never 403, and every listing omits its rows — board index, forum
page, search, profile, alerts, merge picker, sitemap and moderation queue.
Each listing applies the viewer's forum scope inside its query
(`ForumAccess::visibleSql()`), rather than filtering rows after the fact in a
view.

A bypass was rejected on least-privilege grounds: the matrix is the single
source of truth, and an administrator who needs to see a forum grants their
group the permission instead. The moderation queue shows why the rule has to
be uniform: a moderator denied view on a reported forum would otherwise read
the topic title and author in the queue while the topic itself 404s. The same
argument rules out a separate "staff sees everything" mode, which would make
the matrix describe less than what is actually visible. The cost is that staff
can lock their own group out of content; the AdminCP permission page is the
remedy, and an empty visible set is a valid, handled state rather than a
reason to fall back to unfiltered queries.
