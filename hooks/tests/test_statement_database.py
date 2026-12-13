"""JDBC and PDO resource ownership, read pressure and synchronous waits."""
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q

JAVA = '''import java.sql.*;
import java.net.http.HttpClient;
class Store { void load(Connection c, long[] ids, HttpClient http) throws Exception {
 DriverManager.getConnection(url);
 PreparedStatement ps = c.prepareStatement("SELECT id FROM items WHERE id = ?");
 for (long id : ids) {
 ps.setLong(1,id);
 ResultSet rs = ps.executeQuery();
 }
 ResultSet x = ps.executeQuery();
 ResultSet y = ps.executeQuery();
 c.setAutoCommit(false);
 PreparedStatement save = c.prepareStatement("UPDATE items SET seen=true");
 save.executeUpdate();
 http.send(request, handler);
 c.commit();
}
}'''
KT = '''import java.sql.Connection
import java.sql.DriverManager
import java.net.http.HttpClient
fun load(c: Connection, ids: List<Long>, http: HttpClient) {
 DriverManager.getConnection(url)
 val ps = c.prepareStatement("SELECT id FROM items WHERE id = ?")
 for (id in ids) {
 ps.setLong(1,id)
 val rs = ps.executeQuery()
 }
 val x = ps.executeQuery()
 val y = ps.executeQuery()
 c.autoCommit = false
 val save = c.prepareStatement("UPDATE items SET seen=true")
 save.executeUpdate()
 Thread.sleep(1000)
 c.commit()
}'''
PHP = '''<?php
function load(PDO $c, $ids, $id) {
 $c->prepare("SELECT foo FROM bar WHERE id = ?");
 $ps = $c->prepare("SELECT foo FROM bar WHERE id = ?");
 foreach ($ids as $key) {
 $ps->execute([$key]);
 }
 $ps->execute([$id]);
 $ps->execute([$id]);
 $c->beginTransaction();
 $data = curl_exec($handle);
 $c->commit();
}'''


class StatementDatabaseTests(unittest.TestCase):
    def sites(self, source, suffix):
        rows = q._database_findings(source, suffix)
        self.assertFalse(any(row.blocking for row in rows))
        return [(row.line, row.label.split(':')[0]) for row in rows]

    def test_typed_statements_share_one_process(self):
        for suffix, src, owner, lines in (
            ('.php', PHP, 'PDO', [3, 5, 8, 11]),
            ('.java', JAVA, 'JDBC', [4, 8, 11, 15]),
            ('.kt', KT, 'JDBC', [5, 9, 12, 16]),
        ):
            with self.subTest(suffix=suffix), patch.object(q, '_run_scanner', wraps=q._run_scanner) as run:
                self.assertEqual(self.sites(src, suffix), list(zip(lines, [
                    owner + ' DB ' + kind for kind in ('resource', 'per-item', 'repeat', 'wait')])))
                self.assertEqual(run.call_count, 1)

    def test_released_and_managed_resources_and_changed_bindings(self):
        java = JAVA.replace(' DriverManager.getConnection(url);', ' try (Connection db = DriverManager.getConnection(url)) {}')
        java = java.replace('1,id', '1,fixed').replace('ResultSet y', 'ps.setLong(1,key); ResultSet y')
        java = java.replace('http.send', 'c.rollback(); http.send')
        kt = KT.replace('getConnection(url)', 'getConnection(url).use { save(it) }')
        kt = kt.replace('1,id', '1,fixed').replace('val y', 'ps.setLong(1,key)\n val y')
        kt = kt.replace('Thread.sleep', 'c.commit()\n Thread.sleep')
        php = PHP.replace('\n $c->prepare', '\n $used = $c->prepare').replace('[$key]', '[$fixed]')
        php = php.replace('[$id]', '[$other]', 1).replace('$data =', '$c->rollBack(); $data =')
        for suffix, src in (('.java', java), ('.kt', kt), ('.phtml', php)):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.sites(src, suffix), [])

    def test_unknown_clients_and_non_reads_do_not_qualify(self):
        self.assertFalse(self.sites(JAVA.replace('java.sql', 'other.sql'), '.java'))
        self.assertFalse(self.sites(KT.replace('java.sql', 'other.sql'), '.kts'))
        self.assertFalse(self.sites(PHP.replace('PDO $c', 'Other $c'), '.php'))
        for suffix, src in (('.java', JAVA), ('.kt', KT), ('.php', PHP)):
            rows = self.sites(src.replace('SELECT ', 'DELETE '), suffix)
            self.assertFalse(any('per-item' in label or 'repeat' in label for _, label in rows))

    def test_returned_resources_and_reassigned_receivers(self):
        for suffix, src in (
            ('.java', 'import java.sql.*; class Store { Maker m = () -> DriverManager.getConnection(url); }'),
            ('.kt', 'import java.sql.DriverManager\nfun f() = with(ref) { setup(); DriverManager.getConnection(url) }'),
            ('.kt', 'import java.sql.DriverManager\nval a = if (x) { DriverManager.getConnection(url) } else fallback'),
            ('.php', "<?php function f(PDO $c) { $a = fn() => $c->prepare('SELECT x'); }"),
            ('.php', "<?php function f(PDO $c) { $c = new Fake(); $c->prepare('x'); $c->beginTransaction(); sleep(1); }"),
        ):
            with self.subTest(source=src):
                self.assertEqual(self.sites(src, suffix), [])

    def test_old_statement_does_not_validate_a_different_query(self):
        for suffix, src in (
            ('.php', PHP.replace(" foreach", " $ps = $c->prepare('DELETE FROM foo WHERE bar = ?');\n foreach")),
            ('.java', JAVA.replace(" for", ' ps = c.prepareStatement("SELECT id FROM items WHERE id = ? FOR UPDATE");\n for')),
        ):
            with self.subTest(suffix=suffix):
                self.assertFalse(any("per-item" in label or "repeat" in label for _, label in self.sites(src, suffix)))

    def test_assignment_inside_loop_cannot_reuse_previous_sql(self):
        for suffix, src in (
            ('.php', PHP.replace('$ps->execute([$key]);', '$ps = other(); $ps->execute([$key]);')),
            ('.java', JAVA.replace('ps.setLong(1,id);', 'ps = other(); ps.setLong(1,id);')),
        ):
            self.assertFalse(any("per-item" in label or "repeat" in label for _, label in self.sites(src, suffix)))
