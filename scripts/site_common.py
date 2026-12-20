"""Shared helpers for the website scripts (spec #218): build-site.py,
sitecheck.py and the site tests all read the board version through here, so
there is one regex, not four."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_RE = re.compile(r"const RETROBB_VERSION = '([^']+)'")


def read_text(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def write_text(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def board_version(root=ROOT):
    """RETROBB_VERSION from core/helpers.php, or None when it is not found."""
    m = VERSION_RE.search(read_text(os.path.join(root, 'core', 'helpers.php')))
    return m.group(1) if m else None


def append_text(path, text):
    with open(path, 'a', encoding='utf-8') as f:
        f.write(text)
