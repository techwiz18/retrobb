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
# cpanelcheck runs from scripts/cpanel-bench.sh against the Apache bench.
EXCLUDED = {'v2test', 'viewcount-mysql', 'cpanelcheck'}


# The order the gate ran in before suites were discovered. The suites are NOT
# truly order-independent (run alphabetically, deltest, smoke, supertest,
# v22test, vulntest and others fail on data earlier suites leave behind), so
# this stays as the frozen head of the run. Never append here: a new suite is
# found by discovery and runs after these, in name order. Fixing the coupling
# is what would let this list go.
LEGACY_ORDER = [
    'smoke',
    'avatartest',
    'maintenancetest',
    'updateclosuretest',
    'schemagaptest',
    'enginetest',
    'hygienecheck',
    'doccheck_selftest',
    'vulntest',
    'supertest',
    'authzcheck',
    'plugincheck',
    'hookcheck',
    'backlogcheck',
    'queuecheck',
    'uipolishtest',
    'modflow',
    'sessiontest',
    'themecheck',
    'lazytest',
    'v22test',
    'v23test',
    'bugtest',
    'deltest',
    'readonly',
    'admincheck',
    'adminerasetest',
    'concurrency',
    'viewcount',
    'viewstrict',
    'rebuildcheck',
    'importcheck',
    'postbodycheck',
    'emojicheck',
    'hostcheck',
    'installcheck',
    'bincheck',
    'subpathcheck',
    'guardcheck',
    'cryptocheck',
    'proxycheck',
    'mfatest',
    'qrcodcheck',
    'upgradetest',
    'prunetest',
    'livebuildtest',
    'pluginpendingtest',
    'deletedusertest',
    'erasuretest',
    'exporttest',
    'selferasuretest',
    'usedatdefaulttest',
]


def discover(include_excluded=False):
    """Suite names (script stems) in gate order: LEGACY_ORDER, then new ones by name; with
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
    found = set(names)
    head = [n for n in LEGACY_ORDER if n in found]
    return head + sorted(found - set(head))
