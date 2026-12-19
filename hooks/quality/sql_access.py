"""Small literal SELECT shapes shared by the existing database receivers."""
import re

_NAME = r"[a-z_][a-z_0-9]*(?:\.[a-z_][a-z_0-9]*)?"
_COLUMNS = rf"(?:\*|{_NAME}(?:\s*,\s*{_NAME})*)"
_SELECT = rf"\s*select\s+{_COLUMNS}\s+from\s+{_NAME}\s+order\s+by\s+"
_KEY = rf"{_NAME}(?:\s+(?:asc|desc))?"
_LIMIT = r"\s+limit\s+[1-9][0-9]{0,8}"
_RULES = (
    ("offset", rf"{_KEY}(?:\s*,\s*{_KEY})*{_LIMIT}\s+offset\s+[1-9][0-9]{{4,17}}",
     "DB pagination: check skipped rows and index order. Compare keyset paging with a unique tie-breaker"),
    ("random", r"random\s*\(\s*\)" + _LIMIT,
     "DB sampling: check rows scanned and sort cost. Preserve sampling probabilities"),
)


def patterns(text, *, python):
    # Python receives decoded literals. Semgrep checks the complete quoted expression.
    quote = "" if python else "['\"\x60]"
    result = []
    for key, shape, hint in _RULES:
        expression = rf"{quote}{_SELECT}{shape}\s*;?\s*{quote}"
        if python or re.search(expression, text, re.I):
            result.append((key, rf"(?i)^{expression}$", hint))
    return tuple(result)
