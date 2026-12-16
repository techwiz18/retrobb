# The web app never migrates; the deploy runs Database updates and the app only guards

Status: accepted

When the application files are ahead of the database (the core schema is behind), the web app does not run Database updates itself. It closes the board to non-staff with a 503 and a fixed notice (the update closure) and shows staff a banner linking to Database updates. Database updates run from the command line, from AdminCP, or from the deploy task after the files copy.

**Considered options**: migrating on the first admin request or on any first request. DDL inside a visitor's request on shared hosting risks timeouts, half-applied MyISAM states and racing requests, and a failure there leaves the board half-working with no operator watching. The deploy task is the one moment an operator expects changes, so automation belongs there, best-effort: a failed migrate must not fail the file copy, so the closure and banner remain the backstop.

**Consequences**: core migrations stay ledger-less (every file is idempotent, re-run each time, with the schema level as the only marker). Pending plugin migrations only raise the admin banner; they do not close the board. The closure check is core-only and cheap (`Migrator::coreBehind()`), and fails open if the settings read fails.
