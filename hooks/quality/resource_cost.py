"""Single-snapshot resource pressure in Rust, JVM languages and PHP."""
from itertools import chain
import re


def candidate(text, suffix):
    if 'for' in text and any(m in text for m in {'.rs': ('Regex',), '.kt': ('Regex',),
                                               '.java': ('Pattern',), '.php': ('array_search',)}[suffix]):
        return True
    if suffix == '.rs':
        return ('sqlx' in text and text.count('acquire') >= 2 or
                'for' in text and 'reqwest' in text and 'new' in text)
    if suffix == '.php':
        return 'curl_multi_add_handle' in text and 'foreach' in text
    return 'java.net.http.HttpClient' in text and 'newHttpClient' in text and 'for' in text


def _match(name, regex=r'^[a-zA-Z_]\w*$'):
    return {'metavariable-regex': {'metavariable': name, 'regex': regex}}


def _rust(text, db):
    if ('sqlx' in text and text.count('acquire') >= 2 and
            not re.search(r'\b(?:mod|as)\s+sqlx\b|::\s*sqlx\s*;', text)):
        yield 'nested', 'Rust concurrency: check pool capacity while holding the first checkout', [
            {'pattern': 'let $A = $DB.acquire().await?; let $B = $DB.acquire().await?;'},
            *db._receiver(text, db._POOLS), _match('$A', db._NAME),
            {'focus-metavariable': '$B'},
        ]
    if 'reqwest' in text and not re.search(r'\b(?:mod|as)\s+reqwest\b|::\s*reqwest\s*;', text):
        yield 'client', 'Rust concurrency: reuse the HTTP pool across items if isolation permits', [
            {'pattern': 'for $URL in $LIST { let $C = reqwest::Client::new(); '
                        'let $R = $C.get($URL).send().await?; ... }'},
            _match('$LIST', r'^&?\w+$'), _match('$URL'), {'focus-metavariable': '$C'},
            {'pattern-not-regex': r'\b(?:break|return)\b'},
        ]


def _jvm(text, java):
    if not re.search(r'(?m)^\s*import\s+java\.net\.http\.HttpClient\s*(?:;|$)', text):
        return
    if re.search(r'\b(?:class|interface|object|typealias|val|var)\s+HttpClient\b', text):
        return
    header = ('for ($T $REQ : $LIST) { $TYPE $C = HttpClient.newHttpClient(); ' if java else
              'for ($REQ in $LIST) { val $C = HttpClient.newHttpClient()\n')
    yield 'client', 'JVM concurrency: check HTTP client pool reuse across items', [
        {'pattern': header + '$C.send($REQ, $HANDLER); ... }'},
        _match('$LIST'), _match('$REQ'), {'focus-metavariable': '$C'},
        {'pattern-not-regex': r'\b(?:break|return)\b'},
    ]


def _php(text):
    if 'curl_multi_add_handle' not in text or re.search(r'\b(?:namespace|curl_multi_setopt)\b|\bfunction\s+curl_', text):
        return
    yield 'multi', 'PHP concurrency: bound queued curl handles and concurrent sends', [
        {'pattern': '$M = curl_multi_init(); foreach ($LIST as $URL) { '
                    '$H = curl_init($URL); curl_multi_add_handle($M, $H); }'},
        _match('$LIST', r'^\$\w+$'), {'focus-metavariable': '$H'},
    ]


def _cpu(text, suffix):
    if 'for' not in text:
        return
    if suffix == '.php':
        if 'array_search' in text and not re.search(r'\bnamespace\b|\bfunction\s+array_search\b', text):
            yield 'search', 'PHP CPU: repeated scan. Preserve first-match and duplicate semantics', [
                {'pattern': 'foreach ($LIST as $V) { $K = array_search($V, $LIST, true); ... }'},
                _match('$LIST', r'^\$\w+$'), {'pattern-not-regex': r'\b(?:return|break)\b'},
                {'focus-metavariable': '$K'},
            ]
        return
    if suffix == '.rs':
        if 'Regex' not in text or re.search(r'\b(?:mod|as)\s+regex\b|::\s*regex\s*;', text):
            return
        lang = 'Rust'
        loop = 'for $I in $LIST { let $R = regex::Regex::new($LIT).unwrap(); ... }'
    elif suffix == '.java':
        if not re.search(r'(?m)^\s*import\s+java\.util\.regex\.Pattern\s*;', text):
            return
        if re.search(r'\b(?:class|interface|enum|record)\s+Pattern\b', text):
            return
        lang = 'Java'
        loop = 'for ($T $I : $LIST) { $TYPE $R = Pattern.compile($LIT); ... }'
    else:
        if 'Regex' not in text or re.search(r'\bimport\s+[\w.]+\.Regex\b|\b(?:class|typealias|fun|val|var|as)\s+Regex\b', text):
            return
        lang = 'Kotlin'
        loop = 'for ($I in $LIST) { val $R = Regex($LIT); ... }'
    yield 'regex', f'{lang} CPU: reuse the compiled literal pattern across iterations', [
        {'pattern': loop}, _match('$LIST'), _match('$LIT', r'^"[^"$]*"$' if suffix == '.kt' else r'^"[^"]*"$'),
        {'pattern-not-regex': r'\b(?:return|break|throw)\b'}, {'focus-metavariable': '$R'},
    ]


def rules_for(text, suffix, db):
    language = {'.rs': 'rust', '.java': 'java', '.kt': 'kotlin', '.php': 'php'}[suffix]
    checks = (_rust(text, db) if suffix == '.rs' else _php(text) if suffix == '.php'
              else _jvm(text, suffix == '.java'))
    rules, labels = [], {}
    for key, label, patterns in chain(checks, _cpu(text, suffix)):
        rule_id = f'mainframe.cost.{language}-{key}'
        labels[rule_id] = label
        rules.append({'id': rule_id, 'languages': [language], 'message': label, 'severity': 'WARNING',
                      'patterns': patterns, 'options': {'constant_propagation': False, 'go_deeper_stmt': False, 'go_deeper_expr': False}})
    return rules, labels
