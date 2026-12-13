"""Single-snapshot resource pressure in Rust, JVM languages and PHP."""
from itertools import chain
import re


_LOOP_MARKERS = {
    '.rs': ('Regex', 'read_to_string'), '.kt': ('Regex', 'readLines'),
    '.java': ('Pattern', 'readAllLines'), '.php': ('array_search', 'array_merge'),
}
_FRONT = {
    '.rs': ('Rust', 'Vec', 'remove', 'fn $F(..., mut $Q: Vec<$E>, ...)', ('!$Q.is_empty()',), 'let'),
    '.java': ('Java', 'ArrayList', 'remove', '$R $F(..., ArrayList<$E> $Q, ...)', ('(!$Q.isEmpty())',), '$T'),
    '.kt': ('Kotlin', 'ArrayList', 'removeAt', 'fun $F(..., $Q: ArrayList<$E>, ...)',
            ('($Q.isNotEmpty())', '(!$Q.isEmpty())'), 'val'),
    '.php': ('PHP', 'array', 'array_shift', 'function $F(..., array $Q, ...)', ('(!empty($Q))', '($Q)'), ''),
}


def _front_candidate(text, suffix):
    if 'while' not in text:
        return False
    _, collection, method, *_ = _FRONT[suffix]
    if collection not in text or method not in text:
        return False
    if suffix == '.php':
        return re.search(r'\barray\s+\$\w+', text)
    return re.search(rf'\.\s*{method}\s*\(\s*0\s*\)', text)


def candidate(text, suffix):
    if _front_candidate(text, suffix):
        return True
    if suffix == '.php' and 'curl_multi_getcontent' in text and 'curl_multi_exec' in text:
        return True
    if 'Semaphore' in text and ('acquire' in text or 'withPermit' in text):
        return True
    if (suffix == '.rs' and 'tokio' in text and 'timeout' in text and 'spawn' in text
            or suffix == '.java' and 'InterruptedException' in text and 'continue' in text
            or suffix == '.kt' and 'CancellationException' in text and 'catch' in text
            or suffix == '.php' and 'CURLOPT_TIMEOUT' in text and 'curl_exec' in text):
        return True
    if 'for' in text and any(m in text for m in _LOOP_MARKERS[suffix]):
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
    if not re.search(r'(?m)^[ \t]*import\s+java\.net\.http\.HttpClient\s*(?:;|$)', text):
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


def _front(text, suffix):
    if not _front_candidate(text, suffix):
        return
    if suffix == '.rs':
        if re.search(r'\b(?:struct|type|enum|as|trait)\s+Vec\b|::\s*(?:Vec\b|\*)|[{,]\s*Vec\s*[,}]', text):
            return
    elif suffix == '.php':
        if re.search(r'\bnamespace\b|\b(?:function\s+(?:&\s*)?|as\s+)array_shift\b', text, re.I):
            return
    elif (not re.search(r'(?m)^\s*import\s+java\.util\.ArrayList\s*(?:;|$)', text)
          or re.search(r'\b(?:class|interface|record|enum|object|typealias|as)\s+ArrayList\b'
                       r'|(?<!java\.util)\.\s*ArrayList\b', text)):
        return
    # Match the first statement of a typed function and the entire loop body.
    # A reassignment, early exit or additional mutation invalidates this shape.
    lang, _, method, header, conditions, declaration = _FRONT[suffix]
    call = '$REMOVE($Q)' if suffix == '.php' else '$Q.$REMOVE(0)'
    end = '' if suffix == '.kt' else ';'
    assigned = f'{declaration} $ITEM = {call}{end}'

    def loops(*bodies):
        return {'pattern-either': [{'pattern': f'{header} {{ while {condition} {{ {body} }}\n... }}'}
                                   for condition in conditions for body in bodies]}

    patterns = [
        {'pattern-either': [
            loops(call + end, f'$USE({call}){end}'),
            {'patterns': [
                loops(assigned, assigned + '\n$USE($ITEM)' + end),
                _match('$ITEM', r'^\$\w+$' if suffix == '.php' else r'^\w+$'),
                {'metavariable-comparison': {'metavariable': '$ITEM', 'comparison': 'str($ITEM) != str($Q)'}},
            ]},
        ]},
        _match('$REMOVE', f'^{method}$'), {'focus-metavariable': '$REMOVE'},
    ]
    if suffix in ('.java', '.kt'):
        patterns.append({'pattern-inside': 'import java.util.ArrayList;\n...'})
        # A collection consuming its own removed item may be rotating it.
        rotations = loops(f'$Q.$METHOD({call}){end}', assigned + '\n$Q.$METHOD($ITEM)' + end)
        patterns.extend({'pattern-not': p['pattern']} for p in rotations['pattern-either'])
    yield 'front', f'{lang} CPU: repeated front removal. Compare a queue or a single pass', patterns


def _cpu(text, suffix):
    yield from _front(text, suffix)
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
        if not re.search(r'(?m)^[ \t]*import\s+java\.util\.regex\.Pattern\s*;', text):
            return
        if re.search(r'\b(?:class|interface|enum|record)\s+Pattern\b|\b\w+\s+Pattern\s*[,)=;]', text):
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


def _memory(text, suffix):
    if 'for' not in text:
        return
    if suffix == '.php':
        if 'array_merge' in text and not re.search(r'\bnamespace\b|\bfunction\s+array_merge\b', text):
            yield 'merge', 'PHP memory: check growing copies. Preserve string keys and renumbering', [
                {'pattern': '$A = []; foreach ($LIST as $I) { $A = array_merge($A, $I); }'},
                _match('$LIST', r'^\$\w+$'), {'focus-metavariable': '$I'},
            ]
        return
    if suffix == '.rs':
        if 'read_to_string' not in text or re.search(r'\b(?:mod|as)\s+std\b|::\s*std\s*;', text):
            return
        lang = 'Rust'
        loop = 'for $I in std::fs::read_to_string($SOURCE)?.lines() { ... }'
        constraints = []
    elif suffix == '.java':
        if not re.search(r'(?m)^[ \t]*import\s+java\.nio\.file\.Files\s*;', text):
            return
        if re.search(r'\b(?:class|interface|enum|record)\s+Files\b', text):
            return
        lang = 'Java'
        loop = 'for ($T $I : Files.readAllLines($SOURCE)) { ... }'
        constraints = []
    else:
        if not re.search(r'(?m)^[ \t]*import\s+java\.io\.File[ \t]*(?:;[ \t]*)?\r?$', text):
            return
        if re.search(r'\b(?:class|typealias|as)\s+File\b|\bfun\s+\S*readLines\b', text):
            return
        lang = 'Kotlin'
        loop = 'for ($I in $SOURCE.readLines()) { ... }'
        constraints = [{'metavariable-type': {'metavariable': '$SOURCE', 'type': 'java.io.File'}}]
    yield 'lines', f'{lang} memory: whole file for one pass. Check size and streaming safety', [
        {'pattern': loop}, _match('$SOURCE'), *constraints, {'focus-metavariable': '$SOURCE'},
    ]


def _resilience(text, suffix):
    if suffix == '.rs' and 'timeout' in text and 'spawn' in text:
        if not re.search(r'\b(?:mod|as)\s+tokio\b|::\s*tokio\s*;', text):
            yield 'detach', 'Rust resilience: timed-out join detaches work. Check abort and cleanup', [
                {'pattern': 'tokio::time::timeout($D, tokio::spawn($WORK)).await'},
            ]
    if suffix == '.java' and 'InterruptedException' in text and 'continue' in text:
        if not re.search(r'\b(?:class|interface|import)\s+(?:[\w.]+\.)?(?:InterruptedException|Thread)\b', text):
            yield 'interrupt', 'Java resilience: interrupt ignored. Check shutdown and propagation', [
                {'pattern': 'while (true) { try { Thread.sleep(...); } '
                            'catch (InterruptedException $E) { continue; } }'},
                {'focus-metavariable': '$E'},
            ]
    if suffix == '.kt' and re.search(r'(?m)^[ \t]*import\s+kotlinx\.coroutines\.CancellationException\s*$', text):
        if not re.search(r'\b(?:class|typealias|as)\s+CancellationException\b', text):
            yield 'cancel', 'Kotlin resilience: check swallowed cancellation and cleanup', [
                {'pattern-inside': 'suspend fun $F(...) { ... }'},
                {'pattern': 'try { ... } catch ($E: CancellationException) {}'},
                {'focus-metavariable': '$E'},
            ]
    if suffix == '.php' and 'CURLOPT_TIMEOUT' in text and not re.search(r'\bnamespace\b|\bfunction\s+curl_', text):
        start = '$C = curl_init($URL); curl_setopt($C, $OPTION, 0); '
        yield 'timeout', 'PHP resilience: total cURL timeout disabled. Check caller deadline', [
            {'pattern-either': [{'pattern': start + call} for call in ('curl_exec($C);', '$R = curl_exec($C);')]},
            _match('$OPTION', r'^CURLOPT_TIMEOUT(?:_MS)?$'), {'focus-metavariable': '$OPTION'},
        ]


def _dispatch(text, suffix):
    if suffix == '.php':
        if 'curl_multi_getcontent' in text and not re.search(r'\bnamespace\b|\bfunction\s+curl_', text):
            yield 'completion', 'PHP dispatch: confirm transfer completion and outcome before consuming', [
                {'pattern': 'curl_multi_add_handle($M, $H); curl_multi_exec($M, $N); '
                            'return curl_multi_getcontent($H);'},
                _match('$M', r'^\$\w+$'), _match('$H', r'^\$\w+$'),
            ]
        return
    if 'Semaphore' not in text or re.search(r'\b(?:class|object|fun|typealias|as)\s+Semaphore\b', text):
        return
    checks = [_match('$N', r'^[1-9]\d*$'), {'focus-metavariable': '$N'}]
    if suffix == '.rs' and not re.search(r'\b(?:mod|as)\s+(?:tokio|reqwest)\b|::\s*(?:tokio|reqwest)\s*;', text):
        start = 'let $S = tokio::sync::Semaphore::new($N); let $P = $S.acquire().await?; '
        pattern = {'pattern-either': [{'pattern': start + call + 'reqwest::get($URL).await?;'}
                                      for call in ('let $R = ', '')]}
        label = 'Rust'
    elif suffix == '.java' and re.search(r'(?m)^[ \t]*import\s+java\.util\.concurrent\.Semaphore\s*;', text):
        pattern = {'pattern': '$T $S = new Semaphore($N); $S.acquire(); $C.send($REQ, $H);'}
        checks.append({'metavariable-type': {'metavariable': '$C', 'type': 'java.net.http.HttpClient'}})
        label = 'Java'
    elif suffix == '.kt' and all(re.search(rf'(?m)^[ \t]*import\s+kotlinx\.coroutines\.sync\.{name}\s*$', text)
                                 for name in ('Semaphore', 'withPermit')):
        pattern = {'pattern': 'return Semaphore($N).withPermit { $CLIENT.send($REQ) }'}
        label = 'Kotlin'
    else:
        return
    yield 'permit', f'{label} dispatch: fresh permit per send. Check the shared limit', [pattern, *checks]


def rules_for(text, suffix, db):
    if suffix == '.php' and re.search(r'\buse\s+(?:function|const)\s+', text):
        return [], {}
    language = {'.rs': 'rust', '.java': 'java', '.kt': 'kotlin', '.php': 'php'}[suffix]
    checks = (_rust(text, db) if suffix == '.rs' else _php(text) if suffix == '.php'
              else _jvm(text, suffix == '.java'))
    rules, labels = [], {}
    for key, label, patterns in chain(checks, _cpu(text, suffix), _memory(text, suffix), _resilience(text, suffix),
                                      _dispatch(text, suffix)):
        rule_id = f'mainframe.cost.{language}-{key}'
        labels[rule_id] = label
        rules.append({'id': rule_id, 'languages': [language], 'message': label, 'severity': 'WARNING',
                      'patterns': patterns, 'options': {'constant_propagation': False, 'go_deeper_stmt': False, 'go_deeper_expr': False}})
    return rules, labels
