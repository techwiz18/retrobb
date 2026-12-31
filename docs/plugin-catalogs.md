# Publishing a plugin: catalogs, zips and digests

For plugin authors and catalog operators. Everything here is checked against
`core/PluginCatalog.php`, `core/PluginInstaller.php` and `core/Http.php`;
`python3 scripts/doccheck.py` fails if the limits below drift from those files.

A super administrator can install a plugin two ways, both of which stage it
**disabled** (nothing loads until they enable it in AdminCP, Plugins):

- upload a zip, or
- install an entry from a **catalog** they added themselves.

Staging, installing or updating never runs SQL: a disabled plugin's migrations
do not run until the plugin is enabled, and the next Database updates applies
them then.

Hand-copying a folder into `plugins/` keeps working unchanged.

## Zip layout

A plugin zip holds exactly one top-level folder, named for the plugin
identity, with the manifest and bootstrap inside it:

```
my-plugin.zip
  my-plugin/
    plugin.json
    bootstrap.php
    migrations/        (optional)
```

Build it from the directory that contains the plugin folder, so the folder
name is the first path segment:

```sh
zip -r my-plugin-0.2.0.zip my-plugin
```

Rules the installer enforces, in this order, before anything is written:

- The file is a real zip (checked by its content, not its extension) with at
  least one entry.
- Exactly one top-level folder, and no loose files beside it. Its name uses
  only letters, digits, `-` and `_`.
- No `..` or `.` segments, absolute paths, drive prefixes, backslashes, NUL
  bytes or symbolic links.
- At most 500 entries, 5 MB per file and 20 MB unpacked in total. The sizes are
  counted again while unpacking, so a zip that lies about its sizes is refused.
- The unpacked folder passes the same check as a hand-copied plugin:
  `plugin.json` is a JSON object, its `id` equals the folder name, and
  `bootstrap.php` exists. Only the small manifest is read; no plugin code is
  included or run.
- The zip file itself is at most 8 MB (an upload is further limited by the
  host's `upload_max_filesize` and `post_max_size`).

The zip is unpacked to a private folder under `storage/plugin-staging/`, never
straight into `plugins/`, and moved into place only once it validates. An
install is refused if a folder of that name already exists. An update (below)
replaces the folder instead.

## Catalog format

A catalog is one JSON document served over HTTPS:

```json
{
  "format": 1,
  "plugins": [
    {
      "id": "my-plugin",
      "name": "My Plugin",
      "version": "0.2.0",
      "description": "What it does",
      "author": "you",
      "zip_url": "https://example.com/releases/my-plugin-0.2.0.zip",
      "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
    }
  ]
}
```

- `format` must be the number `1`. Any other value, or none, makes the whole
  catalog unreadable with a "format version" message. The version is declared
  so the format can evolve.
- `plugins` is a list of at most 500 entries, and the whole document is at most
  512 KiB.
- Every entry field above is required and must be a non-empty string. An entry
  missing one is skipped and reported on that catalog; the other entries still
  list. Unknown fields are ignored.
- `id` is the plugin identity: letters, digits, `-` and `_`, equal to the zip's
  top-level folder and to the manifest `id`. If the zip's folder differs from
  the entry's `id`, the install is refused and both values are quoted.
- `sha256` is 64 hexadecimal characters (upper or lower case).
- `zip_url` must be an `https://` URL without credentials, at most 500
  characters.
- `version` must start with a letter or digit and use only letters, digits,
  `.`, `+`, `_` and `-`, at most 64 characters. It is compared with PHP
  `version_compare` after removing a leading `v`. An installed plugin whose
  catalog version is greater shows "update available". Its installed version
  is read from its `plugin.json`.

## Computing the digest

The digest is the SHA-256 of the zip file exactly as served at `zip_url`.
Publish the zip, then hash that file and paste the result into the entry:

```sh
sha256sum my-plugin-0.2.0.zip      # Linux
shasum -a 256 my-plugin-0.2.0.zip  # macOS
```

If you rebuild the zip, the digest changes: update the catalog entry in the
same step. A download whose digest does not match is discarded and nothing is
written to `plugins/`.

## Updating an installed plugin

Update is offered for an entry whose `id` matches an installed plugin and
whose `version` is greater. The new zip is downloaded, digest-checked, staged
and validated first. Then the old folder is renamed aside, the new one is moved
in and the old is deleted only after that succeeds; on any failure the old
folder is put back and keeps running. Only files change: the enabled or
disabled state, settings and migration records are untouched, and nothing is
enabled, loaded or migrated in that request. New files under `migrations/`
show up as pending database updates once the plugin is enabled; a disabled
plugin's migrations stay unapplied until then. Apply them with the normal
Database updates step.

## What the board does when it fetches

- No catalog is configured by default. A super administrator adds catalog URLs
  (one per line in the `plugin_catalogs` setting, at most 10) under AdminCP,
  Plugins.
- Catalogs are contacted only when a super administrator opens or refreshes
  that page, never in the background. A good response is cached under
  `storage/cache/` for 5 minutes; "Refresh catalogs" bypasses the cache.
- Catalog fetches time out after 8 seconds and zip downloads after 20; both
  are size-capped. Up to three redirects are followed, and each must also be
  an HTTPS URL.
- A failing catalog shows its error on its own panel; the others are
  unaffected.
- A host with outbound HTTP turned off, or without `allow_url_fopen` or cURL,
  shows an explanation and disables the catalog controls. A host without the
  PHP zip extension disables zip install and upload the same way.

## Trust

HTTPS plus the digest protects against tampering in transit and corrupt or
partial downloads. It does not protect against a malicious catalog operator,
who controls both the zip and its digest. That is why catalogs are added by
the board's operator and none is preconfigured. Plugin code runs with the
site's full privileges once enabled; see the residual-risk list in
[the 1.0 audit](security/audit-1.0.md).

The board checks that a URL is `https://`, not where it points: an HTTPS
catalog or zip address naming localhost, a private network or a cloud metadata
host is not blocked, and DNS rebinding is not defended against. A super
administrator could use that to probe addresses the server can reach (they see
only a status or error, never the response body). Add only catalogs you trust.
