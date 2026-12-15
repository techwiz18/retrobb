"""Lightweight PHP source helpers for static checks."""
import re


def mask_comments(source):
    """Blank comments without shifting offsets or touching quoted strings."""
    return re.sub(
        r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|/\*.*?\*/|(?://|#(?!\[))[^\n]*""",
        lambda match: match[0] if match[1] else re.sub(r'[^\n]', ' ', match[0]),
        source, flags=re.S)
