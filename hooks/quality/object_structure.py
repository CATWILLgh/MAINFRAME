"""Bounded direct receiver graphs from the same Semgrep scan as cost checks."""
from collections import Counter, defaultdict
import re

# Only complete, narrow receiver forms. Semgrep OSS returns interpolated
# messages, not metavariable maps. These short tokens never enter advice.
_FORMS = {
    '.go': ('go', '', 'func ($R $C) $F(...) { ... }', '$R.$X', '$R'),
    '.rs': ('rust', 'impl $C { ... }', 'fn $F(...) { ... }', 'self.$X', 'self'),
    '.java': ('java', 'class $C { ... }', '$T $F(...) { ... }', 'this.$X', 'this'),
    '.kt': ('kotlin', 'class $C', 'fun $F(...) { ... }', 'this.$X', 'this'),
    '.php': ('php', 'class $C { ... }', 'function $F(...) { ... }', '$this->$X', 'this'),
}
_WEB = ('typescript', 'class $C { ... }', '$F(...) { ... }', 'this.$X', 'this')
_GO_RECEIVER = re.compile(r'\bfunc\s*\(\s*\w+(?:\s*\*\s*|\s+)(\w+)\s*\)\s*\w+\s*\(')
_METHOD = 'mainframe.object.method'
_MEMBER = 'mainframe.object.member'
_NAME = re.compile(r'[a-zA-Z_]\w{0,95}', re.ASCII)


def candidate(text, suffix):
    """False excludes small types. None withholds comparison for incomplete coverage."""
    if suffix == '.py' or text.count('\n') < 23 or text.count('{') < 8:
        return False
    if len(text) > 128_000 or text.count('{') > 512 or text.count('.') + text.count('->') > 1024:
        return None
    if suffix == '.go':
        if text.count('func') < 8 or text.count('.') < 8:
            return False
        # A file of free functions or several small receivers cannot qualify.
        owners = Counter(m[1] for m in _GO_RECEIVER.finditer(text))
        return any(count >= 8 for count in owners.values())
    if suffix == '.rs':
        if text.count('fn ') < 8 or text.count('self.') < 8:
            return False
        return True if text.count('impl ') == 1 else None
    if text.count('this') < 8:
        return False
    if text.count('class ') != 1 or re.search(r'\b(?:extends|static|super)\b|\bthis\s*\[|\bthis\s*\.\s*#', text):
        return None
    return True


def rules_for(suffix):
    language, owner, method, access, receiver = _FORMS.get(suffix, _WEB)
    langs = [language] if language != 'typescript' else ['javascript', 'typescript']
    inside = [{'pattern-inside': owner}] if owner else []
    # Keep method scope separate from the enclosing class. An ellipsis in
    # a single enclosing pattern can associate a field with every sibling.
    method_id = '$C|$F|' + receiver
    return [
        {'id': key, 'languages': langs, 'severity': 'INFO', 'message': message,
         'patterns': inside + patterns, 'options': {'constant_propagation': False}}
        for key, message, patterns in (
            (_METHOD, method_id, [{'pattern': method}]),
            (_MEMBER, method_id + '|$X', [{'pattern-inside': method}, {'pattern': access}]),
        )
    ]


def _groups(rows, text, split):
    lines = text.split('\n')
    methods, members = {}, defaultdict(list)
    for item in rows:
        meta = item['extra']['message'].split('|')
        if len(meta) not in (3, 4):
            return
        owner, name, receiver = meta[:3]
        owner = owner.removeprefix('*')
        if not all(_NAME.fullmatch(token) for token in (owner, *meta[1:])):
            return
        if owner.startswith('Test') or owner.endswith(('Test', 'Tests', 'Spec')):
            continue
        key = owner, name, receiver
        start, end = item['start']['line'], item['end']['line']
        if not 1 <= start <= end <= len(lines):
            return
        if len(meta) == 3:
            if key in methods:
                return
            methods[key] = (start, end)
        else:
            members[key].append((start, meta[3]))
    if set(members) - methods.keys():
        return
    # Expression-bodied methods, field initializers and nested scopes may
    # bridge two apparent groups outside the captured method ranges.
    if any(key[2] == 'this' for key in methods):
        if len(re.findall(r'\bthis\b', text)) != sum(map(len, members.values())):
            return
    by_owner, counted, first = defaultdict(dict), defaultdict(set), {}
    calls, bare = defaultdict(set), defaultdict(set)
    previous = 0
    for key, (start, end) in sorted(methods.items(), key=lambda pair: pair[1]):
        owner, name, receiver = key
        if start <= previous or name in by_owner[owner]:
            return
        previous = end
        refs = members[key]
        body = '\n'.join(lines[start - 1:end]).partition('{')[2]
        # Withhold the graph on escapes, dynamic lookups, nested receivers,
        # missing edges or an access attributed to a different body.
        if (not body or re.search(r'\b(?:function|class|fn|func)\b', body)
                or len(re.findall(rf'\b{receiver}\b', body)) != len(refs)
                or any(not start <= line <= end for line, _ in refs)):
            return
        access = rf'\b{receiver}\s*(?:\.|->)\s*([a-zA-Z_]\w*)'
        if name in ('constructor', '__construct'):
            if len(re.findall(access + r'\s*=(?!=)', body)) != len(refs):
                return
            continue
        by_owner[owner][name] = {field for _, field in refs}
        calls[owner].update(re.findall(access + r'\s*\(', body))
        if receiver == 'this':
            bare[owner].update(re.findall(r'(?<![.\w>$])\b[a-zA-Z_]\w*', body))
        if (len({line for line, _ in refs}) >= 2 and
                re.search(r'(?:[-+*/%&|^]=|\+\+|--|\(|\b(?:if|for|while|match)\b)', body)):
            counted[owner].add(name)
            first.setdefault(owner, start)
    for owner, graph in by_owner.items():
        known = set(graph).union(*graph.values())
        if calls[owner] - graph.keys() or bare[owner] & known:
            continue
        if split(graph, counted[owner]):
            yield first[owner], owner


def groups(rows, text, split):
    if not 8 <= len(rows) <= 1536:
        return []
    try:
        return list(_groups(rows, text, split))
    except (TypeError, KeyError, ValueError, AttributeError):
        return []
