# Every list pages through one `?page=` address and redirects out-of-range pages

A list is any screen that shows a paged set of rows: topics in a forum, posts in
a topic, members, search results, private messages, alerts, the moderation
queue, bans, the mod log and the MFA overview. Before this decision each list
repeated its own page arithmetic, published its own page address, and chose its
own out-of-range behaviour. Topics published `/topic/<slug>.t<id>/page-N` and
redirected `?page=N` to it; everything else published `?page=N`. Three lists
clamped a page past the end to the last page; the rest rendered an empty page.
The mod log used a second parameter, `modpage`, and a hand-rolled pager.

We unified the page address on `?page=N` for every list. The pretty
`/page-N` form is no longer canonical: a request for it gets a 301 to the
query form, so existing topic links keep working. The board is pre-1.0 and has
no meaningful external link corpus, so the readability of the path form does
not outweigh one address form that every list and every pager can build.

An out-of-range page — a requested number greater than the page count — gets a
302 to the last page with `Cache-Control: no-store`. The target can change as
rows are added or removed. The alternatives were a 404 and an empty list. A 404 is
defensible for a resource that does not exist, but a paged list's later pages
appear and disappear as rows are added and removed, so a bookmarked page 4
becomes a dead end through nobody's mistake. The three lists that already
clamped showed the behaviour users expect; the empty page was the defect.
Redirecting also canonicalises the address, which the bare `?page=999` URL
otherwise duplicates.

One page value owns the requested number, the page count, the clamped number
and the URL of any page, built from the current list path and the query
parameters that are not the page. The pager partial consumes it and does no
arithmetic of its own. The seam stops at the controllers: listing models keep
their existing page/offset signatures, because a model's offset arithmetic is
already uniform and has not caused the drift this decision addresses.

Consequences: a list that parses its own page parameter or computes its own
page count is now a defect, detected by a static check rather than a convention.
Page one has no special address — the canonical URL of page one is the list's
bare URL. An old `?modpage=N` link lands on page one. A list that adds a new
filter parameter must keep it through the page value's URLs, or paging silently
drops the filter.
