"""Concentrated disjoint member usage without retaining code in state."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q

TEMPLATES = {
    '.ts': ('class Service {', 'runN() {', 'this.', ';', '}'),
    '.java': ('class Service {', 'void runN() {', 'this.', ';', '}'),
    '.kt': ('class Service {', 'fun runN() {', 'this.', '', '}'),
    '.php': ('<?php\nclass Service {', 'public function runN() {', '$this->', ';', '}'),
    '.go': ('package p', 'func (s *Service) RunN() {', 's.', '', ''),
    '.rs': ('impl Service {', 'fn runN(&mut self) {', 'self.', ';', '}'),
}
TEMPLATES['.js'] = TEMPLATES['.ts']


def example(ext, count=8, bridge=False):
    start, method, access, end, stop = TEMPLATES[ext]
    lines = [start]
    for i in range(count):
        field = 'left' if i < 4 else 'right'
        lines += [method.replace('N', str(i)), f'  {access}{field} += 1{end}',
                  f'  {access}{"left" if i == 6 and bridge else field} += 2{end}', '}']
    return '\n'.join(lines + [stop]) + '\n'


class ObjectStructureTests(unittest.TestCase):
    def test_explicit_member_groups_and_bridges(self):
        for suffix in TEMPLATES:
            with self.subTest(suffix=suffix):
                hits = q._database_findings(example(suffix), suffix)
                self.assertEqual(len(hits), 1)
                self.assertIn('structure:', hits[0].label)
                self.assertNotIn('Service', str(hits))
                self.assertFalse(hits[0].blocking)
                for source in (example(suffix, 7), example(suffix, bridge=True),
                               example(suffix).replace('Service', 'ServiceTest'),
                               example(suffix).replace('run7', 'run6').replace('Run7', 'Run6')):
                    self.assertFalse(q._database_findings(source, suffix))

    def test_hidden_and_cross_component_links_stay_silent(self):
        for bridge in ('this.run1(); this.run5();', 'this.left++; this.right++;',
                       'const alias = this; alias.right++;', "this['right']++;"):
            with self.subTest(bridge=bridge):
                source = example('.ts').replace('run0() {', 'run0() {\n' + bridge)
                self.assertFalse(q._database_findings(source, '.ts'))

    def test_python_reuses_growth_tree_and_suppresses_unparseable_baseline(self):
        from test_python_structure import example as py_example
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            path = work / 'part.py'
            path.write_text(py_example())
            scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertEqual(len([r for r in scan.rows if 'structure:' in r.label]), 1)
            path.write_text(py_example() + 'def invalid(')
            scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertNotIn(q._OBJECT_CHANNEL, scan.channels)

    def test_accessors_unresolved_calls_and_implicit_bridges(self):
        for suffix, source in [
            ('.ts', example('.ts').replace(' += 1', ' = input').replace(' += 2', ' = input')),
            ('.ts', example('.ts').replace(' += 1', '()').replace(' += 2', '()')),
            ('.kt', example('.kt').replace('this.left += 1', 'this.left += 1; run7()', 1)),
            ('.kt', example('.kt').replace('fun run0', 'fun sum() = this.left + this.right\nfun run0')),
            ('.ts', example('.ts').replace('run0()', 'constructor() { this.run0(); this.run5(); }\nrun0()')),
            ('.java', example('.java').replace('void run0', 'void bridge() { run1(); run6(); }\nvoid run0')),
            ('.java', example('.java').replace('this.left += 1', 'this.left += 1; right += 3', 1)),
        ]:
            with self.subTest(suffix=suffix, source=source):
                self.assertFalse(q._database_findings(source, suffix))

    def test_no_launch_for_tiny_or_unrelated_types(self):
        with patch.object(q, '_run_scanner') as run:
            for suffix in TEMPLATES:
                self.assertFalse(q._database_findings(example(suffix, 2), suffix))
            run.assert_not_called()

    def test_go_needs_enough_methods_on_one_receiver_before_launch(self):
        source = example('.go')
        free = source.replace('func (s *Service) ', 'func ')
        mixed = source.replace('*Service', 'Other', 4)
        with patch.object(q, '_run_scanner') as run:
            self.assertFalse(q._object_candidate(free, '.go'))
            self.assertFalse(q._object_candidate(mixed, '.go'))
            self.assertFalse(q._database_findings(free, '.go'))
            self.assertFalse(q._database_findings(mixed, '.go'))
            run.assert_not_called()
        self.assertTrue(q._object_candidate(source.replace('*Service', 'Service', 4), '.go'))
        self.assertTrue(q._object_candidate(source.replace('s *Service', 's*Service'), '.go'))

    def test_only_new_groups_and_no_stored_identifiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            path = work / 'part.ts'
            state = dict(state_root=work / 'state')
            path.write_text(example('.ts', 7))
            for n in range(2):
                args = ('scope', work, str(n))
                q.capture_before(*args, [path], **state)
                path.write_text('\n' * n + example('.ts'))
                note = q.record_after(*args, **state).advisory or ''
                self.assertEqual(note.count('structure:'), int(n == 0))
                self.assertNotIn('Service', note)
                for record in (work / 'state').rglob('*.json'):
                    self.assertNotIn('Service', record.read_text())
                self.assertEqual(q.check_completion('scope', work, **state), q.QualityResult())
            path = work / 'part.test.ts'
            path.write_text(example('.ts'))
            scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertFalse(any('structure:' in row.label for row in scan.rows))

    def test_removing_comments_cannot_create_new_structure_or_cost(self):
        for suffix, before, after in [
            ('.ts', '// static\n' + example('.ts'), example('.ts')),
            ('.ts', 'Promise.all(xs.map(x => fetch(x))); // task\n', 'Promise.all(xs.map(x => fetch(x)));\n'),
            ('.py', 'import requests\nrequests.get(u, timeout=None) # task\n',
             'import requests\nrequests.get(u, timeout=None)\n'),
        ]:
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp).resolve()
                path = work / ('part' + suffix)
                state = dict(state_root=work / 'state')
                args = ('scope', work, 'op')
                path.write_text(before)
                q.capture_before(*args, [path], **state)
                path.write_text(after)
                note = q.record_after(*args, **state).advisory or ''
                self.assertNotIn('structure:', note)
                self.assertNotIn('concurrency:', note)
                self.assertNotIn('resilience:', note)

    def test_incomplete_class_review_does_not_create_new_findings_when_scope_shrinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            path = work / 'part.ts'
            state = dict(state_root=work / 'state')
            for n, extra in enumerate(('class Another {}', 'const a = [' + '{},' * 505 + '];')):
                args = ('scope', work, str(n))
                path.write_text(example('.ts') + '\n' + extra)
                q.capture_before(*args, [path], **state)
                path.write_text(example('.ts'))
                self.assertNotIn('structure:', q.record_after(*args, **state).advisory or '')

    def test_missing_graph_support_preserves_database_and_cost_results(self):
        from test_database_advice import JS
        original = q._quality_module

        def load(name):
            if name == 'python_structure':
                raise FileNotFoundError(name)
            return original(name)

        with tempfile.TemporaryDirectory() as tmp, patch.object(q, '_quality_module', side_effect=load):
            work = Path(tmp).resolve()
            path = work / 'part.ts'
            path.write_text(JS + 'Promise.all(xs.map(x => fetch(x)));\n' + example('.ts'))
            scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertEqual({row.channel for row in scan.rows if 'Node ' in row.label},
                             {q._DB_CHANNEL, q._COST_CHANNEL})
            self.assertNotIn(q._OBJECT_CHANNEL, scan.channels)
            self.assertEqual([i.key for i in scan.issues], ['scanner:object'])
