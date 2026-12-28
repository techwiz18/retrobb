# cPanel-like test bench

The regression gate serves the board with `php -S` and `public/router.php`.
Production is Apache with the real `.htaccess` files, filled by
`deploy/cpanel.yml`. The bench runs that second shape locally.

```sh
sh scripts/mysql-up.sh
sh scripts/cpanel-bench.sh auto            # cpanelcheck + smoke, then tears down
sh scripts/cpanel-bench.sh auto cpanelcheck vulntest
RETROBB_CPANEL_KEEP=1 sh scripts/cpanel-bench.sh auto   # keep it up
sh scripts/cpanel-bench.sh --down <ns>     # remove a kept bench
```

Namespace `<ns>` gives container `retrobb-cpanel-<ns>`, port `84<ns>`,
database `retrobb_cpanel_<ns>` and a docker volume for the docroot.
`storage/cpanel-bench.env` names the running bench (`. storage/cpanel-bench.env`).

## What it reproduces

- Apache with `mod_rewrite`, `AllowOverride All` and the package root as the
  docroot, so the root `.htaccess` routes into `public/`.
- The deploy: the runtime set from the working tree (uncommitted edits included)
  is committed to a throwaway repo and the tasks in `deploy/cpanel.yml` run
  against a docroot that already holds `config.php`, with the production path
  swapped for the bench's. If the task list changes, the bench follows it.
- Files owned by `www-data`, like a suexec account; shared-host limits from
  `docker/cpanel-php.ini` (memory, execution time, `expose_php`).
- Nested subfolder fixtures: a configured board at `/garden/board` and a
  fresh no-config package copy at `/garden/forum`, both served through the
  real package-root `.htaccess`; `cpanelcheck` covers the installer redirect,
  assets, routing, 404 and the code/data forbid rules (issue #317).

## What it does not

CloudLinux/CageFS, LiteSpeed, PHP-FPM or the host's real PHP build,
`disable_functions`/`open_basedir`, MariaDB (the bench uses the dev MySQL 8) and
Exim. Fixtures are seeded from the checkout (`bin/seed.php` is never deployed),
then the deploy's own migrate runs over that schema.

`scripts/cpanelcheck.py` holds the bench-only assertions (403 on code and data
paths, no listings, static assets, what the deploy copy keeps and omits).
Other suites can run against it by name; ones that assume `php -S` or
`/app/config.php` may not.
