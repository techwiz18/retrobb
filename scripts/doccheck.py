#!/usr/bin/env python3
"""Assert that README claims match the source they describe.

Motivated by a run of doc bugs that code review never catches, because the
README is prose and nothing checked it:

  * a version named in the README that no CHANGELOG entry exists for
    (an invented "v0.5.1")
  * a "current release" that had drifted from RETROBB_VERSION
  * a seed credential (`admin`/`admin123`) presented as if it were the
    account the web installer creates
  * a backticked path that does not exist (a file cited that shipped nowhere)
  * a test count that no longer matched what the suite reports

Only mechanically decidable claims are checked here. Judgement calls --
"is this sentence still true in spirit" -- remain a human/review job.

Usage:
  python3 scripts/doccheck.py            # static checks
  python3 scripts/doccheck.py --live     # also run vulntest and compare counts
                                         # (needs a board on $RETROBB_TEST_BASE)
  python3 scripts/doccheck.py --release  # also the release-time gate: CHANGELOG
                                         # [Unreleased] is empty and its newest
                                         # section is RETROBB_VERSION. Run by
                                         # package-release.sh and on a live push
                                         # built from a version tag.

Exit 0 = claims consistent. Exit 1 = a claim contradicts source. Exit 2 = setup.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
DEVELOPER_CHANGELOG = ROOT / "DEVELOPER_CHANGELOG.md"
HELPERS = ROOT / "core" / "helpers.php"

# Backticked tokens that legitimately name something with no repo path:
# URL routes, placeholders, and gitignored runtime dirs.
ALLOW = {
    "/topic/...",
    "/topic/welcome-to-retrobb.t1",
    "storage/",
}

# Host paths the README uses only as deployment examples (not repo paths).
DEPLOY_ROOTS = ("public_html/", "www/")

# Files the README tells the reader to CREATE, and gitignored runtime paths.
# Their absence is correct in a fresh clone, so it is not an error. A typo of
# a TRACKED path is still caught, because it is in neither set and does not
# resolve.
EXEMPT = {
    "config.php",       # gitignored; the reader creates it from the example
    "bootstrap.php",    # a plugin author creates this, per the plugin example
    "plugin.json",      # likewise
    "storage/",         # gitignored runtime dir
}


def tracked_files() -> set[str]:
    r = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return set(r.stdout.split())


def strip_fences(text: str) -> str:
    """Drop fenced code blocks: they hold examples the reader types or
    creates (a plugin's bootstrap.php), not repo paths to verify."""
    return re.sub(r"```.*?```", "", text, flags=re.S)


def looks_like_path(token: str) -> bool:
    """A repo path, not a shell command, URL, or English phrase."""
    if "://" in token or " " in token or "\t" in token:
        return False
    if any(ch in token for ch in "><|&$=*;"):
        return False
    if token.startswith("/") or token.startswith(DEPLOY_ROOTS):
        return False
    return "/" in token or token.endswith((".php", ".py", ".md", ".sql"))


def resolves(token: str, tracked: set[str]) -> bool:
    """Tracked-in-git, present on disk, or an intentionally-exempt name."""
    if token in EXEMPT or token in tracked:
        return True
    if (ROOT / token).exists():
        return True
    if "/" not in token and (ROOT / "scripts" / token).exists():
        return True
    return False

failures: list[str] = []


def fail(msg: str) -> None:
    failures.append(msg)
    print(f"  FAIL {msg}")


def ok(msg: str) -> None:
    print(f"  ok   {msg}")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def prerelease_claims(readme: str) -> list[str]:
    """Versions the README calls the current pre-release.

    Deliberately scoped to one line and to the token straight after the
    phrase: a greedy version of this regex once reached into a later paragraph
    and reported whichever backticked token it found there.
    """
    return re.findall(r"Current (?:pre-release|release)[^\n]*?`([^`]+)`", readme)


def check_version_agreement(readme: str) -> None:
    """The 'current pre-release' line must equal RETROBB_VERSION."""
    m = re.search(r"const RETROBB_VERSION = '([^']+)'", read(HELPERS))
    if not m:
        fail("could not parse RETROBB_VERSION from core/helpers.php")
        return
    version = m.group(1)

    # The README should name the current version somewhere.
    if version in readme:
        ok(f"current version {version} is named in the README")
    else:
        fail(f"RETROBB_VERSION {version} appears nowhere in the README")

    # Nothing may claim to be the current release under a different number.
    for c in prerelease_claims(readme):
        if c != version:
            fail(f"README calls {c} the current pre-release; source says {version}")


def check_versions_exist(readme: str, changelog: str) -> None:
    """Every fully-qualified version in the README needs a CHANGELOG entry."""
    # x.y.z or x.y.z-beta.n / x.y.z-rc.n etc.
    tokens = set(re.findall(r"\b(\d+\.\d+\.\d+(?:-[a-z]+\.\d+)?)\b", readme))
    for t in sorted(tokens):
        if t in changelog:
            ok(f"version {t} has a CHANGELOG entry")
        else:
            fail(f"README names version {t} with no matching CHANGELOG entry")


def check_roadmap_shipped(readme: str, changelog: str) -> None:
    """Versions under 'Shipped' must actually have shipped."""
    section = re.search(
        r"\*\*Shipped\*\*(.*?)(?=\n\*\*|\Z)", readme, re.S
    )
    if not section:
        return
    for minor in re.findall(r"\*\*v(\d+\.\d+)\*\*", section.group(1)):
        if re.search(rf"^## \[{re.escape(minor)}\.", changelog, re.M):
            ok(f"roadmap marks v{minor} shipped and CHANGELOG agrees")
        else:
            fail(f"roadmap marks v{minor} shipped but no CHANGELOG entry exists")


def check_paths(readme: str) -> None:
    """Backticked path-like tokens must exist (or be intentionally exempt)."""
    body = strip_fences(readme)
    tracked = tracked_files()
    tokens = set()
    for raw in re.findall(r"`([^`\n]+)`", body):
        t = raw.strip().rstrip(".,;:")
        if t in ALLOW or not looks_like_path(t):
            continue
        tokens.add(t)
    for t in sorted(tokens):
        if resolves(t, tracked):
            ok(f"path {t} exists")
        else:
            fail(f"README cites `{t}` but it does not exist")


def check_seed_credentials(readme: str) -> None:
    """The seed password must never be presented as the installer's account."""
    if "admin123" not in readme:
        return
    hits = [
        ln for ln in readme.splitlines() if "admin123" in ln
    ]
    # Require the mention to be scoped to the command-line path.
    scoped = any(
        re.search(r"command[- ]line|Option B|seed", ln, re.I) for ln in hits
    )
    if scoped:
        ok("seed credentials are scoped to the command-line path")
    else:
        fail(
            "README states admin/admin123 without scoping it to the CLI seed "
            "-- the web installer creates the account the user types"
        )


def check_test_count(readme: str, live: bool) -> None:
    """The claimed vulntest count must match the reported count."""
    m = re.search(r"vulntest\.py`? covers (\d+) security checks", readme)
    if not m:
        return
    claimed = int(m.group(1))
    if not live:
        print(f"  --   test count {claimed} (run with --live to verify)")
        return
    script = ROOT / "scripts" / "vulntest.py"
    env = dict(os.environ)
    r = subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, env=env
    )
    got = re.search(r"RESULT: (\d+) passed", r.stdout)
    if not got:
        fail("could not parse vulntest result (is the board running?)")
        return
    actual = int(got.group(1))
    if actual == claimed:
        ok(f"test count {claimed} matches vulntest's report")
    else:
        fail(f"README claims {claimed} security checks; suite reports {actual}")


def check_stability_claims(readme: str) -> None:
    """A pre-release version must not be advertised as stable.

    Keeps the beta -> stable flip honest: while RETROBB_VERSION carries a
    -beta/-rc/-alpha suffix, the README must not claim production readiness.
    When the version goes stable this check falls silent on its own.
    """
    m = re.search(r"const RETROBB_VERSION = '([^']+)'", read(HELPERS))
    version = m.group(1) if m else ""
    if not re.search(r"-(beta|rc|alpha)", version):
        return
    claims = [
        "production-ready", "production ready", "ready for a real forum",
        "ready for everyone", "stable release", "battle-tested",
    ]
    hits = [c for c in claims if re.search(re.escape(c), readme, re.I)]
    if hits:
        fail(f"pre-release {version} is advertised as stable: {hits}")
    else:
        ok(f"pre-release {version} makes no stability claims")


def current_version() -> str:
    m = re.search(r"const RETROBB_VERSION = '([^']+)'", read(HELPERS))
    return m.group(1) if m else ""


def parse_version(version: str) -> tuple[int, int, bool] | None:
    """(major, minor, is_prerelease) or None when unparseable."""
    m = re.match(r"(\d+)\.(\d+)\.\d+(-[0-9A-Za-z.]+)?$", version)
    return (int(m.group(1)), int(m.group(2)), bool(m.group(3))) if m else None


def readme_section(readme: str, start: str, end: str) -> str:
    a = readme.find(start)
    if a < 0:
        return ""
    b = readme.find(end, a + len(start))
    return readme[a:b if b >= 0 else len(readme)]


def check_status_claims(readme: str) -> None:
    """The Status section must describe the release stage RETROBB_VERSION is in."""
    v = parse_version(current_version())
    if not v:
        return
    status = readme_section(readme, "## 🚦 Status", "\n## ").lower()
    if not status:
        return
    major, _minor, pre = v
    stale = []
    if major >= 1:
        for phrase in ("beta software", "has not reached 1.0"):
            if phrase in status:
                stale.append(phrase)
    if major >= 1 and not pre:
        for phrase in ("release candidate", "release-candidate", "soak"):
            if phrase in status:
                stale.append(phrase)
    if stale:
        fail(f"README Status describes an earlier stage than {current_version()}: {stale}")
    else:
        ok("README Status matches the release stage")

    # "Not built yet" items must not also be listed as shipped.
    m = re.search(r"Not built yet:\*\*([^\n]*(?:\n  [^\n]*)*)", readme)
    if m:
        shipped = readme_section(readme, "**Current pre-release", "**Next**").lower()
        for item in re.split(r",\s*(?:and\s+)?|\s+and\s+", m.group(1).replace("\n", " ").strip(" .")):
            words = re.findall(r"[a-z-]+", item.lower())
            tail = " ".join(words[-2:])
            if tail and tail in shipped:
                fail(f"README says '{item.strip()}' is not built yet but lists it as shipped")


def check_roadmap_planned(readme: str) -> None:
    """Nothing under 'Planned' may be a version at or below the current one."""
    v = parse_version(current_version())
    block = readme_section(readme, "**Planned**", "\nVote on features")
    if not v or not block:
        return
    major, minor, pre = v
    bad = []
    for m in re.finditer(r"^- \*\*v(\d+)\.(\d+)\*\*", block, re.M):
        planned = (int(m.group(1)), int(m.group(2)))
        # v1.0 is still "planned" while only a 1.0 pre-release exists.
        if planned < (major, minor) or (planned == (major, minor) and not pre):
            bad.append(f"v{planned[0]}.{planned[1]}")
    if bad:
        fail(f"README lists {bad} as planned but {current_version()} is already out")
    else:
        ok("roadmap 'Planned' lists only versions still ahead")


def check_release_ready() -> None:
    """Release-time gate (--release): the CHANGELOG is cut for this version."""
    version = current_version()
    text = read(CHANGELOG) if CHANGELOG.exists() else ""
    sections = list(re.finditer(r"^## \[([^\]]+)\][^\n]*\n", text, re.M))
    if not sections or sections[0].group(1).lower() != "unreleased":
        fail("CHANGELOG has no [Unreleased] section at the top")
        return
    unreleased = text[sections[0].end():sections[1].start() if len(sections) > 1 else len(text)]
    left = [f for f in os.listdir(ROOT / "changelog.d") if f != "README.md"] if (ROOT / "changelog.d").is_dir() else []
    if left:
        fail(f"changelog.d still holds {len(left)} fragment(s): run python3 scripts/changelog.py assemble first")
    else:
        ok("no changelog fragments left to assemble")
    if unreleased.strip():
        fail("CHANGELOG [Unreleased] is not empty: move it under the release being cut")
    else:
        ok("CHANGELOG [Unreleased] is empty")
    if len(sections) < 2 or sections[1].group(1) != version:
        newest = sections[1].group(1) if len(sections) > 1 else "none"
        fail(f"newest CHANGELOG section is [{newest}], RETROBB_VERSION is {version}")
    else:
        ok(f"newest CHANGELOG section is [{version}]")

    dev_text = read(DEVELOPER_CHANGELOG) if DEVELOPER_CHANGELOG.exists() else ""
    if not dev_text:
        fail("DEVELOPER_CHANGELOG.md is missing")
    else:
        dev_sections = list(re.finditer(r"^## \[([^\]]+)\][^\n]*\n", dev_text, re.M))
        if not dev_sections or dev_sections[0].group(1).lower() != "unreleased":
            fail("DEVELOPER_CHANGELOG has no [Unreleased] section at the top")
        else:
            dev_unreleased = dev_text[dev_sections[0].end():
                                     dev_sections[1].start() if len(dev_sections) > 1 else len(dev_text)]
            if dev_unreleased.strip():
                fail("DEVELOPER_CHANGELOG [Unreleased] is not empty: move it under the release being cut")
            else:
                ok("DEVELOPER_CHANGELOG [Unreleased] is empty")


def php_int(src: str, const: str) -> int | None:
    """Value of `const NAME = 5;` or `= 5 * 1024 * 1024;` in PHP source."""
    m = re.search(rf"const {const} = (\d+(?: \* \d+)*);", src)
    if not m:
        return None
    n = 1
    for part in m.group(1).split("*"):
        n *= int(part)
    return n


def check_plugin_catalog_doc() -> None:
    """docs/plugin-catalogs.md must quote the shipped limits, and the route
    matrix must list every /admin/plugins/* route."""
    doc_path = ROOT / "docs" / "plugin-catalogs.md"
    if not doc_path.exists():
        fail("docs/plugin-catalogs.md is missing")
        return
    doc = read(doc_path)
    cat = read(ROOT / "core" / "PluginCatalog.php")
    inst = read(ROOT / "core" / "PluginInstaller.php")
    # (label, source value, divisor, regex whose one group is the number as the
    # doc words it). Anchoring each number to its own label means a stray
    # matching number elsewhere on the page cannot satisfy the check.
    want = [
        ("PluginCatalog::FORMAT", php_int(cat, "FORMAT"), 1, r"`format` must be the number `(\d+)`"),
        ("PluginCatalog::MAX_ENTRIES", php_int(cat, "MAX_ENTRIES"), 1, r"`plugins` is a list of at most (\d+) entries"),
        ("PluginCatalog::MAX_CATALOGS", php_int(cat, "MAX_CATALOGS"), 1, r"`plugin_catalogs` setting,\s+at most (\d+)\)"),
        ("PluginCatalog::CACHE_SECONDS (minutes)", php_int(cat, "CACHE_SECONDS"), 60, r"cached under\s+`storage/cache/` for (\d+) minutes"),
        ("PluginCatalog::MAX_BODY (KiB)", php_int(cat, "MAX_BODY"), 1024, r"document is at most\s+(\d+) KiB"),
        ("PluginInstaller::MAX_ENTRIES", php_int(inst, "MAX_ENTRIES"), 1, r"At most (\d+) entries,"),
        ("PluginInstaller::MAX_FILE_BYTES (MiB)", php_int(inst, "MAX_FILE_BYTES"), 1048576, r"(\d+) MB per file"),
        ("PluginInstaller::MAX_TOTAL_BYTES (MiB)", php_int(inst, "MAX_TOTAL_BYTES"), 1048576, r"(\d+) MB unpacked"),
        ("PluginInstaller::MAX_ZIP_BYTES (MiB)", php_int(inst, "MAX_ZIP_BYTES"), 1048576, r"zip file itself is at most (\d+) MB"),
    ]
    for label, raw, div, pattern in want:
        if raw is None:
            fail(f"{label}: constant not found in source")
            continue
        shown = str(raw // div)
        m = re.search(pattern, doc)
        if m is None:
            fail(f"docs/plugin-catalogs.md has no sentence stating {label} (expected /{pattern}/)")
        elif m.group(1) == shown:
            ok(f"{label} = {shown} stated")
        else:
            fail(f"docs/plugin-catalogs.md says {m.group(1)} for {label}, source says {shown}")
    matrix = read(ROOT / "docs" / "security" / "route-matrix.md")
    for path in re.findall(r"#\^(/admin/plugins/[a-z/]+)\$#", read(ROOT / "public" / "index.php")):
        if f"`{path}`" in matrix:
            ok(f"route-matrix lists {path}")
        else:
            fail(f"route-matrix.md has no row for {path}")


def main() -> int:
    if not README.exists():
        print("SETUP: README.md not found")
        return 2
    readme = read(README)
    changelog = read(CHANGELOG) if CHANGELOG.exists() else ""
    live = "--live" in sys.argv

    print("doccheck: README claims vs source")
    print("- version agreement")
    check_version_agreement(readme)
    print("- versions named")
    check_versions_exist(readme, changelog)
    print("- roadmap 'shipped' claims")
    check_roadmap_shipped(readme, changelog)
    print("- cited paths")
    check_paths(readme)
    print("- seed credentials")
    check_seed_credentials(readme)
    print("- test count")
    check_test_count(readme, live)
    print("- stability claims")
    check_stability_claims(readme)
    print("- release stage (Status, roadmap)")
    check_status_claims(readme)
    check_roadmap_planned(readme)
    print("- plugin catalog doc vs code")
    check_plugin_catalog_doc()
    if "--release" in sys.argv:
        print("- release gate (CHANGELOG cut for this version)")
        check_release_ready()

    if failures:
        print(f"\nRESULT: {len(failures)} claim(s) contradict source")
        return 1
    print("\nRESULT: README claims consistent with source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
