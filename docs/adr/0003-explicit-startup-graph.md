# The startup graph is explicit, and web code never includes a CLI script

`core/Bootstrap.php` holds one ordered `FILES` list that every entry point
loads: the front controller, the installer and the CLI scripts. There is no
autoloader and no per-mode subset. A new file under `core/`, `models/` or
`controllers/` goes in that list, and the hygiene suite fails naming it when it
does not. A mode call (`web()` or `cli()`) is the only boot an entry point
needs; the rest of its head is its own policy.

The graph is explicit because the alternative, an autoloader, trades a
greppable list for a rule that is invisible at the call site: a fresh install
that dies on a missing class is the bug this list exists to prevent, and it
must be catchable by reading one file and by a static check. Loading
definitions has no side effects, so each mode may load classes it never uses.

Web code never includes a CLI script (`bin/*.php`). A CLI script's mode call is
the web-exposure refusal: `Bootstrap::cli()` answers a non-CLI request with an
empty 404 and exits before anything loads. That refusal lives in the module, so
a new bin script cannot forget it, and no `bin/` file carries its own SAPI
check. `Migrator::run()` calls the migration code in-process, and the demo
seeder is the one CLI script a trusted caller may include — it calls
`Bootstrap::cli()` itself, which is safe because a repeated boot is a no-op and
it still refuses a direct web request.

The guard static check records the single exemption this creates: the startup
module is the one place besides `core/Guard.php` allowed to emit a refusal
status, because this is a mode contract rather than a request refusal. The
exemption is one rule wide and one file wide, and the file must still contain
that refusal, so a controller that invents one still fails the check.

CLI keeps PHP's own uncaught-exception trace: no handler is installed in that
mode, because an operator debugging a failed command wants the cause, not a
friendly page.
