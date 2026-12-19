"""Execution and receiver evidence for SQLx, JDBC and PDO plan advice."""
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


PAGE = "SELECT id FROM items ORDER BY id LIMIT 25 OFFSET 10000"
SAMPLE = "SELECT id FROM items ORDER BY random() LIMIT 1"
RUST = f'''async fn load(pool: &sqlx::PgPool) {{
    let rows = sqlx::query("{PAGE}").fetch_all(pool).await?;
    let one = sqlx::query("{SAMPLE}").fetch_one(pool).await?;
}}'''
JAVA = f'''import java.sql.*;
class Store {{ void load(Connection c, Statement stmt) throws Exception {{
    PreparedStatement page = c.prepareStatement("{PAGE}");
    ResultSet rows = page.executeQuery();
    ResultSet one = stmt.executeQuery("{SAMPLE}");
}} }}'''
KT = f'''import java.sql.Connection
import java.sql.Statement
fun load(c: Connection, stmt: Statement) {{
    val page = c.prepareStatement("{PAGE}")
    val rows = page.executeQuery()
    val one = stmt.executeQuery("{SAMPLE}")
}}'''
PHP = f'''<?php
function load(PDO $c) {{
    $page = $c->prepare('{PAGE}');
    $page->execute();
    $one = $c->query("{SAMPLE}");
}}'''


class AccessStatementTests(unittest.TestCase):
    def test_literal_sites_share_one_scan(self):
        for suffix, source, lines in (
            (".rs", RUST, [2, 3]), (".java", JAVA, [3, 5]),
            (".kt", KT, [4, 6]), (".php", PHP, [3, 5]),
        ):
            with self.subTest(suffix=suffix), patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
                rows = q._database_findings(source, suffix)
                self.assertEqual([row.label.split(":")[0] for row in rows], ["DB pagination", "DB sampling"])
                self.assertEqual({row.channel for row in rows}, {q._ACCESS_CHANNEL})
                self.assertEqual([row.line for row in rows], lines)
                self.assertFalse(any(row.blocking for row in rows))
                run.assert_called_once()

    def test_no_execution_or_wrong_receiver(self):
        for suffix, source in (
            (".rs", RUST.replace(".await?", "")),
            (".rs", RUST.replace("&sqlx::PgPool", "&fake::PgPool")),
            (".rs", "use sqlx::PgPool;\n" + RUST.replace("&sqlx::PgPool", "fake::PgPool")
             .replace("(pool).await", "(&pool).await")),
            (".rs", "mod sqlx {}\n" + RUST),
            (".rs", "struct sqlx;\n" + RUST),
            (".rs", "use crate::drivers::sqlx::{self, PgPool};\n" + RUST),
            (".rs", "use crate::drivers::{sqlx::{PgPool, self}};\n" + RUST),
            (".rs", RUST.replace("let rows", "let later = async move { let rows").replace("}", "}; }")),
            (".rs", RUST.replace("let rows", "let pool = fake(); let rows")),
            (".java", JAVA.replace("page.executeQuery()", "other.executeQuery()").replace("Statement stmt", "Fake stmt")),
            (".kt", KT.replace("page.executeQuery()", "other.executeQuery()").replace("stmt: Statement", "stmt: Fake")),
            (".java", JAVA.replace("java.sql", "fake.sql")),
            (".kt", KT.replace("java.sql", "fake.sql")),
            (".kt", KT.replace("val page", "val c = Fake()\n    val stmt = Other()\n    val page")),
            (".java", JAVA.replace("class Store", "class Statement {} class Connection {} class Store")),
            (".php", PHP.replace("PDO $c", "Fake $c")),
            (".php", PHP.replace("$page =", "$c = fake(); $page =")),
            (".php", PHP.replace("$page =", "if ($test) { $c = fake(); } $page =")),
            (".php", PHP.replace("$page->execute();", "$page = fake(); $page->execute();").replace("->query", "->prepare")),
        ):
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))

    def test_dynamic_sql_and_data_literals(self):
        for suffix, source in (
            (".java", JAVA.replace("SELECT id", 'SELECT " + field + "')),
            (".kt", KT.replace("SELECT id", "SELECT $field")),
            (".php", PHP.replace("SELECT id", "SELECT $field").replace("'", '"')),
            (".rs", RUST.replace("sqlx::query", "fake::query")),
        ):
            with self.subTest(suffix=suffix):
                self.assertFalse(q._database_findings(source, suffix))

    def test_direct_chained_and_borrowed_calls(self):
        for suffix, source in (
            (".rs", "use sqlx::{self, PgPool};\n" + RUST),
            (".rs", RUST.replace("&sqlx::PgPool", "sqlx::PgPool").replace("(pool).await", "(&pool).await")),
            (".rs", "use sqlx::PgPool;\n" + RUST.replace("&sqlx::PgPool", "&PgPool")),
            (".java", JAVA.replace("stmt.executeQuery", "c.createStatement().executeQuery")),
            (".kt", KT.replace("stmt.executeQuery", "c.prepareStatement").replace('1")', '1").executeQuery()')),
            (".php", PHP.replace("$c->query", "$c->prepare").replace('1");', '1")->execute();')),
        ):
            with self.subTest(suffix=suffix):
                rows = q._database_findings(source, suffix)
                self.assertEqual([row.label.split(":")[0] for row in rows], ["DB pagination", "DB sampling"])
