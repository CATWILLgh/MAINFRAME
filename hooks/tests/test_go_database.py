"""Go database ownership advice via the managed native Semgrep invocation."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


IMPORTS = '''package store
import (
    s "database/sql"
    p "github.com/jackc/pgx/v5/pgxpool"
    x "github.com/jackc/pgx/v5"
)
'''


def inspect_snapshot(text):
    path = Path("worker.go")
    with patch.object(q, "_scan_syntax_advice", return_value=([], set(), None)), \
         patch.object(q, "_read_source", return_value=q.SourceSnapshot(text, True)):
        return q._read_edit_scans([path], Path("."), q.time.monotonic() + 5)[path]


def scanner_output(data):
    def run(command, **options):
        options["stdout"].write(data.encode())
        return subprocess.CompletedProcess(command, 0)
    return run


def scan(text):
    result = inspect_snapshot(text)
    if result.issues:
        raise AssertionError(result.issues)
    return [row for row in result.rows if row.channel in {q._SEMGREP_GO_CHANNEL, q._GO_READ_CHANNEL}]


class GoDatabaseTests(unittest.TestCase):
    def test_explicit_discards_share_one_typed_scan(self):
        cases = [
            ("*s.DB", 'Query("sql")', "Close"),
            ("*s.Tx", 'QueryContext(ctx, "sql")', "Close"),
            ("*s.Conn", 'QueryContext(ctx, "sql")', "Close"),
            ("*s.Stmt", 'Query()', "Close"),
            ("*s.DB", "Conn(ctx)", "Close"),
            ("*s.DB", 'Prepare("sql")', "Close"),
            ("*s.Conn", 'PrepareContext(ctx, "sql")', "Close"),
            ("*s.DB", "Begin()", "Rollback"),
            ("*s.Conn", "BeginTx(ctx, nil)", "Rollback"),
            ("*p.Pool", "Begin(ctx)", "Rollback"),
            ("*p.Conn", "BeginTx(ctx, opts)", "Rollback"),
            ("*x.Conn", "BeginTx(ctx, opts)", "Rollback"),
            ("x.Tx", "Begin(ctx)", "Rollback"),
            ("*p.Pool", "Acquire(ctx)", "Release"),
            ("x.Tx", 'Query(ctx, "sql")', "Close"),
            ("*p.Conn", 'Query(ctx, "sql")', "Close"),
            ("*s.DB", 'QueryRowContext(ctx, "sql")', "Scan"),
            ("*s.Stmt", 'QueryRow()', "Scan"),
            ("*p.Pool", 'QueryRow(ctx, "sql")', "Scan"),
            ("*x.Conn", "SendBatch(ctx, batch)", "Close"),
        ]
        lines = []
        for i, (receiver, call, hint) in enumerate(cases):
            lhs = "_" if hint == "Scan" or call.startswith("SendBatch") else "_, _"
            lines.append(f"func work{i}(db {receiver}) {{ {lhs} = db.{call} }}")
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            rows = scan(IMPORTS + "\n".join(lines))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(len(rows), len(cases), [r.label for r in rows])
        for i, row in enumerate(sorted(rows, key=lambda r: r.line)):
            receiver, call, hint = cases[i]
            with self.subTest(receiver=receiver, call=call):
                self.assertEqual(row.line, IMPORTS.count("\n") + i + 1)
                self.assertIn("." + call.split("(")[0] + ":", row.label)
                self.assertIn(hint, row.label)
                self.assertFalse(row.blocking)

    def test_aliases_do_not_implicate_an_unrelated_client(self):
        text = IMPORTS + '''import sql "example.org/sql"
import pgxpool "example.org/pgxpool"
type Repo struct { db *s.DB }
func work(r Repo, fake *sql.DB, other *pgxpool.Pool) error {
    _, _ = fake.Begin()
    _, _ = other.Query(ctx, "unrelated")
    if _, err := r.db.BeginTx(ctx, nil); err != nil { return err }
    tx, err := r.db.Begin()
    if err != nil { return err }
    _ = tx
    return nil
}
'''
        self.assertEqual(sorted(row.line for row in scan(text)), [13, 14])

    def test_basename_collision_skips_only_the_ambiguous_family(self):
        text = '''package store
import (
    "database/sql"
    other "example.org/sql/v2"
    "github.com/jackc/pgx/v5"
    fake "example.org/pgx/v5"
    pool `github.com/jackc/pgx/v5/pgxpool`
)
func work(db *other.DB, tx fake.Tx, p *pool.Pool) {
    _, _ = db.Begin()
    _, _ = tx.Begin(ctx)
    _, _ = p.Begin(ctx)
}
'''
        self.assertEqual([(r.line, r.label.split(":")[0]) for r in scan(text)], [(12, "Go pgxpool.Begin")])

    def test_canonical_imports_and_named_transactions(self):
        text = '''package store
import "database/sql"
import "github.com/jackc/pgx/v5"
import "github.com/jackc/pgx/v5/pgxpool"
func work(db *sql.DB, p *pgxpool.Pool, conn *pgx.Conn) error {
    _, _ = db.Begin()
    _, _ = conn.Begin(ctx)
    tx, err := p.BeginTx(ctx, opts)
    _ = tx
    return err
}
'''
        self.assertEqual(sorted(row.line for row in scan(text)), [6, 7, 8])

    def test_preexisting_deferred_cleanup_is_not_a_named_discard(self):
        text = IMPORTS + '''func (r Repo) work(db *s.DB) error {
    var tx *s.Tx
    defer func() { if tx != nil { _ = tx.Rollback() } }()
    tx, err := db.Begin()
    _ = tx
    return err
}
func (r Repo) other(db *s.DB) error {
    var rows *s.Rows
    defer func() { if rows != nil { _ = rows.Close() } }()
    rows, err := db.Query("sql")
    if err != nil { return err }
    _ = rows
    return nil
}
func cleanup(t *testing.T, db *s.DB) error {
    tx := (*s.Tx)(nil)
    t.Cleanup(func() { if tx != nil { _ = tx.Rollback() } })
    tx, err := db.Begin()
    _ = tx
    return err
}
'''
        self.assertEqual(scan(text), [])

    def test_incomplete_block_comment_cannot_invent_an_import(self):
        source = 'package p\n' + '/* ' * 2000 + '\nimport "database/sql"\n_, _ = db.Begin()'
        with patch.object(q, "_semgrep_findings", return_value=[]) as run:
            self.assertEqual(q._go_db_findings(source), [])
            run.assert_not_called()

    def test_invalid_scanner_locations_leave_independent_markers_intact(self):
        text = IMPORTS + 'func work(db *s.DB) { _, _ = db.Begin() } // TODO: example\n'
        for position in (1, {}, {"line": {}}, {"line": True}, {"line": 999}):
            output = json.dumps({"results": [{"check_id": "mainframe.go.sql-begin",
                                              "start": position, "end": {"line": 7}}]})
            with self.subTest(position=position), patch.object(q, "_run_scanner", side_effect=scanner_output(output)):
                result = inspect_snapshot(text)
                self.assertEqual([issue.key for issue in result.issues], ["scanner:semgrep-go"])
                self.assertNotIn(q._SEMGREP_GO_CHANNEL, result.channels)
                self.assertTrue(any(row.blocking and "TODO" in row.label for row in result.rows))

    def test_retained_results_and_other_clients_are_quiet(self):
        text = IMPORTS + '''type Fake struct{}
func work(db *s.DB, pool *p.Pool, f *Fake) (any, error) {
    _, _ = db.Exec("no rows")
    _, _ = f.Query("unrelated")
    { db := f; _, _ = db.Begin() }
    tx, err := pool.Begin(ctx)
    if err != nil { return nil, err }
    defer tx.Rollback(ctx)
    rows, _ := db.Query("sql")
    defer rows.Close()
    _ = db.QueryRow("sql").Scan(&value)
    _ = pool.SendBatch(ctx, batch).Close()
    _ = tx.Commit(ctx)
    return db.Conn(ctx)
}
'''
        self.assertEqual(scan(text), [])

    def test_inapplicable_files_do_not_start_semgrep(self):
        with patch.object(q, "_semgrep_findings", return_value=[]) as run:
            for source in (
                'package p\nimport "example.org/sql"\n',
                'package p\nimport _ "database/sql"\n',
                'package p\n// import "database/sql"\n',
                'package p\nvar sample = `import "database/sql"`\n',
                'package p\nimport . "database/sql"\n',
            ):
                scan(source + 'func work(db *Fake) { _, _ = db.Begin() }')
            scan(IMPORTS + 'func work(db *s.DB) { _, _ = db.Exec("sql") }')
            scan(IMPORTS + 'func work(db *s.DB) { return db.Begin() }')
            scan(IMPORTS + 'func work(db *s.DB) { for _, item := range items { use(db.Query(item)) } }')
            run.assert_not_called()

    def test_existing_discard_stays_quiet_and_sql_is_not_persisted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            work = root / "repo"
            work.mkdir()
            path = work / "store.go"
            source = IMPORTS + 'func work(db *s.DB) { _, _ = db.Query("private query") }\n'
            path.write_text(source)
            state = dict(state_root=root / "state", state_namespace="db-check")
            args = ("same", str(work), "edit")
            q.capture_before(*args, [path], **state)
            path.write_text(source + 'func second(db *s.DB) { _, _ = db.Begin() }\n')
            advice = q.record_after(*args, **state).advisory or ""
            self.assertIn("sql.Begin:", advice)
            self.assertNotIn("sql.Query:", advice)
            for entry in (root / "state").rglob("*"):
                if entry.is_file():
                    self.assertNotIn(b"private query", entry.read_bytes())

    def test_timeout_once_and_missing_baseline_never_becomes_a_new_finding(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            work = root / "repo"
            work.mkdir()
            path = work / "store.go"
            path.write_text(IMPORTS + "func work(db *s.DB) { _, _ = db.Begin() }\n")
            state = dict(state_root=root / "state", state_namespace="db-check")
            args = ("same", str(work))
            for op in ("first", "again"):
                with patch.object(q, "_run_scanner", side_effect=subprocess.TimeoutExpired("semgrep", 1)) as run, \
                     patch.object(q, "_scan_syntax_advice", return_value=([], set(), None)):
                    before = q.capture_before(*args, op, [path], **state)
                    self.assertTrue(run.called)
                path.write_text(path.read_text() + "\n")
                after = q.record_after(*args, op, succeeded=True, **state)
                advice = (before.advisory or "") + (after.advisory or "")
                self.assertEqual(advice.count("Semgrep"), int(op == "first"))
                self.assertNotIn(".Begin:", advice)
            self.assertEqual(q.check_completion(*args, **state), q.QualityResult())

    def test_native_scan_is_clipped_to_remaining_edit_budget(self):
        source = IMPORTS + 'func work(db *s.DB) { _, _ = db.Begin() }'
        with patch.object(q.subprocess, "run", side_effect=scanner_output('{"results":[]}')) as run:
            q._go_db_findings(source)
            self.assertEqual(run.call_args.kwargs["timeout"], 2)
            token = q._SCAN_DEADLINE.set(q.time.monotonic() + 0.4)
            try:
                q._go_db_findings(source)
                self.assertLessEqual(run.call_args.kwargs["timeout"], 0.4)
            finally:
                q._SCAN_DEADLINE.reset(token)
