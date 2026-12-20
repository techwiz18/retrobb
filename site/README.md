# Project website (`site/`)

Static HTML + CSS for the RetroBB project site (spec #218). One tiny dependency-free script (`assets/skin.js`, the
skin switcher), no external requests, no cookies. Not part of the runtime set, the
release zip or the `live` branch.

## Working on it

- Build: `python3 scripts/build-site.py` (writes the git-ignored `dist/site/`;
  open `dist/site/index.html` in a browser).
- Check: `sh scripts/sitecheck.sh` (build, then internal links, version equals
  `RETROBB_VERSION`, no external resource loads, then its own tests). CI runs it
  as a separate step; it is not part of `gate.sh`.
- Mobile: `python3 scripts/sitemobile.py` (after a build) opens every page at 760px in each skin and fails on sideways scroll; it skips when Playwright/chromium is missing and is not part of `sitecheck.sh` or the gate.
- Add a page: drop `site/pages/<slug>.html` (nested folders give nested URLs).
  Header lines `title:` (required), `nav:` (label; omit to hide from the nav),
  `order:` (nav position, unique across the site: sitecheck fails on ties), then a line `---`, then the body HTML. Use
  `{{root}}` for links between pages (`<a href="{{root}}download.html">`) and
  `{{version}}` for the version. Pages need no edit to any shared file.
- Skins: Classic, Midnight, Silver, each Light, Dark or Auto, picked from the
  board's own strip ("Skin: Classic Midnight Silver · Theme: Light Dark Auto",
  current choice bold, the rest link-styled buttons; the `.skinswitch` rules are
  copied from `style-retro.css` at build time) built by `assets/skin.js` and kept in `localStorage` only. Markup is always
  Classic + Auto, so JS off falls back to that; sitecheck enforces it, plus no
  cookies and no inline scripts.
- Shared chrome: `site/layout.html`. Styles: `site/assets/site.css` (the Classic
  tokens are prepended from `public/assets/style-retro.css` at build time).
- Docs pages come from the allowlist in `scripts/site_docs.py` (`DOCS`, ADRs, README install section); a doc is published only when listed there, and `EXCLUDED` paths never are. To publish a new doc, add a `DOCS` row and its `DESCRIPTIONS` entry. The docs index groups rows in `_index_page`; a row with no group still appears, under "Other". The Security page is a summary built from the audit's findings counts, never the audit text: finding-level detail stays on GitHub. Shared helpers (the `RETROBB_VERSION` reader) live in `scripts/site_common.py`; `build-site.py --root <dir>` builds from a copy of the tree, which the tests use so they never write into the repo.
- Pages generated from other sources (docs, changelog): add a function to
  `GENERATORS` in `scripts/build-site.py` returning `Page` objects.

## Regenerating the screenshots

`site/assets/shots/` (Gallery page) comes from a throwaway test board, never
the dev board or `retrobb_live`:

```sh
sh scripts/mysql-up.sh
RETROBB_TEST_NS=60 sh scripts/testenv.sh      # use a free namespace; board on :81<ns>
. storage/test.env
# optional: add a few fake members for a fuller member list (example.com emails only)
python3 scripts/capture-site-shots.py         # needs python3 playwright + chromium, Pillow
sh scripts/testenv.sh --down
```

The script signs in as the seeded `admin`, sets the `retrobb_skin` and
`retrobb_theme` cookies, writes `<skin>-<mode>-<page>.png` (pages: index,
topic, members, admin; plus `mobile`, a 760px topic view) and palette-quantises
each PNG (about 20 to 35 KB). It refuses a base that is not localhost or is
:8080. Check each image for real names or addresses before committing.

## Maintainer steps (one-off, in GitHub)

1. Repository Settings, Pages: set Source to **GitHub Actions**.
2. Merge to `main`; `.github/workflows/pages.yml` builds and deploys when
   `site/**`, `docs/**` or the version change. Run it by hand from the Actions
   tab with "Run workflow" if needed.
3. Custom domain (later): set it under Settings, Pages, add the DNS record it
   names, and tick "Enforce HTTPS". Links are relative, so no site change is needed.
