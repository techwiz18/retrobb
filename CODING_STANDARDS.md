# Coding standards

Review-time rules that automated checks cannot substitute for. Mechanical
rules belong in a suite or a linter; this file is for judgement calls.

## Security compatibility

Security defaults fail closed. A compatibility shim that weakens a security
control must be:

- explicit opt-in and default off;
- named for removal, with a documented upgrade path;
- covered by a regression test;
- called out in the changelog.

A silent fallback that restores the old weaker behaviour is a review failure,
even when it keeps an existing deployment working.

## Failures leave a trace

A `catch` or `@` that degrades a feature (an update check, a cache write, a
remote fetch) must leave evidence: `error_log` with the cause, or a reason the
operator can see. "Could not check" that hides a 404 reads as "offline" and
survives for releases. Validate the reply too: an HTTP 200, not merely
parseable JSON.

## Tests observe behaviour

A test that parses generated markup asserts the property a user observes —
area painted, text present, a field's value — not the exact serialisation of
it. Locking a format is a last resort: when the markup is a contract consumed
elsewhere (for example `<time data-local-time>` rewritten by `forum.js`), say
why in the test and name the emitter and consumer beside the assertion.
(Issue #87: a QR test rebuilt the matrix from the path text and passed while the
code rendered blank.)

For form fields and input attributes, use the shared `field_value(html, name)`
and `input_attrs(html, name)` helpers in `scripts/_webtest.py`; they find the
field by name and parse its attributes order-independently instead of locking
a template's attribute order.

A static seam guard is the exception: it scans source text, so its assertion
names the token it forbids. The scan is the subject, not a serialisation —
say so in the test, beside the seam it guards.

## Change surface

Every signature change to a model or controller helper gets an `### Internal`
changelog line, even when only in-repo callers use it. An out-of-tree caller
cannot see the diff, so the changelog is its only notice. (Spec #97:
`ForumAccess::forumIds()` became private and the listing models gained a
required viewer.)
