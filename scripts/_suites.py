"""Which scripts/*.py files are regression suites.

A suite is any script that imports `_harness` or reads RETROBB_TEST_BASE, so a
new suite needs no registration anywhere: dropping the file in scripts/ is
enough. (The old hand-kept SUITES list in runtests.py was a merge hotspot:
every parallel ticket appended to it.) Only a script that matches the rule but
must NOT run in the gate is named here, with the reason.
"""
import os

SCRIPTS = os.path.dirname(os.path.abspath(__file__))

# Library and tooling that mention the markers without being suites.
NOT_SUITES = {'_harness', '_webtest', '_suites', 'runtests', 'doccheck', 'capture-site-shots'}

# Match the rule but need their own board or zips, so they are run by hand.
EXCLUDED = {'v2test', 'viewcount-mysql'}


def discover(include_excluded=False):
    """Sorted suite names (script stems) for the gate to run; with
    include_excluded, also the by-hand suites (for static scans of every suite)."""
    names = []
    for fname in os.listdir(SCRIPTS):
        if not fname.endswith('.py'):
            continue
        stem = fname[:-3]
        if stem in NOT_SUITES or (stem in EXCLUDED and not include_excluded):
            continue
        with open(os.path.join(SCRIPTS, fname), encoding='utf-8') as fh:
            text = fh.read()
        if '_harness' in text or 'RETROBB_TEST_BASE' in text:
            names.append(stem)
    return sorted(names)
