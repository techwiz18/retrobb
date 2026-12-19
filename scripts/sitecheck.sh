#!/bin/sh
# Build the project website and check it (spec #218). Needs only python3;
# CI runs this as its own step, deliberately outside gate.sh / runtests.py.
# Run from the repo root.
set -e
python3 scripts/build-site.py
python3 scripts/sitecheck.py
python3 -W ignore::ResourceWarning scripts/sitecheck_test.py
python3 -W ignore::ResourceWarning scripts/sitedocs_test.py
python3 scripts/site_docs_test.py
python3 -W ignore::ResourceWarning scripts/sitehelp_test.py
