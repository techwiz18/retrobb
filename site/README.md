# Project website (`site/`)

Static HTML + CSS for the RetroBB project site (spec #218). No JavaScript
framework, no external requests, no cookies. Not part of the runtime set, the
release zip or the `live` branch.

## Working on it

- Build: `python3 scripts/build-site.py` (writes the git-ignored `dist/site/`;
  open `dist/site/index.html` in a browser).
- Check: `sh scripts/sitecheck.sh` (build, then internal links, version equals
  `RETROBB_VERSION`, no external resource loads, then its own tests). CI runs it
  as a separate step; it is not part of `gate.sh`.
- Add a page: drop `site/pages/<slug>.html` (nested folders give nested URLs).
  Header lines `title:` (required), `nav:` (label; omit to hide from the nav),
  `order:` (nav position), then a line `---`, then the body HTML. Use
  `{{root}}` for links between pages (`<a href="{{root}}download.html">`) and
  `{{version}}` for the version. Pages need no edit to any shared file.
- Shared chrome: `site/layout.html`. Styles: `site/assets/site.css` (the Classic
  tokens are prepended from `public/assets/style-retro.css` at build time).
- Docs pages come from the allowlist in `scripts/site_docs.py` (`DOCS`, ADRs, README install section); a doc is published only when listed there, and `EXCLUDED` paths never are. To publish a new doc, add a `DOCS` row and its `DESCRIPTIONS` entry.
- Pages generated from other sources (docs, changelog): add a function to
  `GENERATORS` in `scripts/build-site.py` returning `Page` objects.

## Maintainer steps (one-off, in GitHub)

1. Repository Settings, Pages: set Source to **GitHub Actions**.
2. Merge to `main`; `.github/workflows/pages.yml` builds and deploys when
   `site/**`, `docs/**` or the version change. Run it by hand from the Actions
   tab with "Run workflow" if needed.
3. Custom domain (later): set it under Settings, Pages, add the DNS record it
   names, and tick "Enforce HTTPS". Links are relative, so no site change is needed.
