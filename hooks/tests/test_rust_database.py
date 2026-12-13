"""Exercise the managed Rust parser against direct SQLx and lock use."""
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


READ = 'sqlx::query("SELECT name FROM users WHERE id = $1").bind(id).fetch_one(pool).await?'
GET = "let response = reqwest::get(url).await?;"
SLEEP = "tokio::time::sleep(std::time::Duration::from_secs(2)).await;"


def scan(body):
    source = """async fn load(pool: &sqlx::PgPool, ids: Vec<i64>, mu: &tokio::sync::Mutex<i32>) -> Result<(), Error> {
""" + body + "\nOk(())\n}\n"
    return q._database_findings(source, ".rs")


class RustDatabaseTests(unittest.TestCase):
    def test_discards_reads_and_waits_share_one_advisory_scan(self):
        body = f"""let _ = pool.begin().await?;
for id in ids {{
    let row = {READ};
}}
let first = {READ};
let second = {READ};
let mut tx = pool.begin().await?;
sqlx::query("DELETE FROM jobs").execute(&mut *tx).await?;
{GET}
tx.commit().await?;
let _guard = mu.lock().await;
{SLEEP}"""
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            rows = scan(body)
        self.assertEqual([(row.line, row.label.split(":")[0]) for row in rows], [
            (2, "Rust DB resource"), (4, "Rust DB per-item"), (6, "Rust DB repeat"),
            (10, "Rust DB wait"), (13, "Rust DB wait"),
        ])
        self.assertFalse(any(row.blocking for row in rows))
        self.assertEqual(run.call_count, 1)

    def test_qualified_or_imported_type_and_bound_field(self):
        source = f"""use sqlx::PgPool;
async fn load(pool: &PgPool) {{
    let _ = pool.begin().await;
    for user in users.iter() {{
        let row = {READ.replace("bind(id)", "bind(user.id)").replace("fetch_one", "fetch_optional")};
    }}
}}"""
        self.assertEqual([row.line for row in q._database_findings(source, ".rs")], [3, 5])

    def test_shadowed_and_foreign_receivers_stay_silent(self):
        source = f"""use sqlx::PgPool;
async fn work(pool: &fake::PgPool, mu: &other::Mutex<i32>) {{
    let _ = pool.begin().await?;
    let tx = pool.begin().await?;
    {GET}
    let guard = mu.lock().await;
    {SLEEP}
}}
async fn shadow(pool: &sqlx::PgPool) {{
    let pool = fake();
    let _ = pool.begin().await?;
}}"""
        self.assertEqual(q._database_findings(source, ".rs"), [])

    def test_skip_redefined_crate_names(self):
        body = f"""use local::sqlx;
mod tokio {{}}
use mock as reqwest;
async fn run(pool: &sqlx::PgPool, mu: &tokio::sync::Mutex<i32>) {{
    let _ = pool.begin().await?;
    for id in ids {{ let row = {READ}; }}
    let guard = mu.lock().await;
    {GET}
}}"""
        self.assertEqual(q._database_findings(body, ".rs"), [])

    def test_raii_and_handoffs_release_before_wait(self):
        body = f"""let _tx = pool.begin().await?;
let tx = pool.begin().await?;
tx.commit().await?;
{GET}
let tx = pool.begin().await?;
tx.rollback().await?;
{SLEEP}
let tx = pool.begin().await?;
finish(tx).await?;
{GET}
let guard = mu.lock().await;
drop(guard);
{SLEEP}
let guard = mu.lock().await;
let resp = reqwest::get({{ drop(guard); url }}).await?;
let _ = mu.lock().await;
{GET}
{{ let guard = mu.lock().await; }}
{SLEEP}"""
        self.assertEqual(scan(body), [])

    def test_check_discarded_commit_errors_without_reporting_explicit_rollbacks(self):
        body = """let mut tx = pool.begin().await?;
sqlx::query("DELETE FROM jobs").execute(&mut *tx).await?;
let _ = tx.commit().await;
let tx = pool.begin().await?;
let _ = tx.rollback().await;
let tx = pool.begin().await?;
tx.commit().await?;"""
        rows = scan(body)
        self.assertEqual([row.line for row in rows if "commit" in row.label], [4])

    def test_rwlock_wait_requires_actual_wait_and_nonzero_seconds(self):
        source = f"""use tokio::sync::RwLock;
async fn run(mu: &RwLock<u32>) {{
    let guard = mu.write().await;
    {SLEEP}
    drop(guard);
    let guard = mu.read().await;
    {GET}
    drop(guard);
    let guard = mu.read().await;
    {SLEEP.replace("from_secs(2)", "from_secs(0)")}
    drop(guard);
    let guard = mu.write().await;
    let later = reqwest::get(url);
    drop(guard);
    later.await?;
}}"""
        self.assertEqual([row.line for row in q._database_findings(source, ".rs")], [4, 7])

    def test_similar_reads_with_distinct_inputs_and_terminal_calls(self):
        body = f"""for id in ids {{
    let a = {READ.replace("bind(id)", "bind(fixed)")};
    let b = {READ.replace("$1", "$1 FOR UPDATE")};
    let c = {READ.replace("sqlx::", "mock::")};
    let d = {READ};
    break;
}}
for id in ids {{
    let row = {READ};
    break
}}
'outer: for id in ids {{
    let row = {READ};
    break 'outer;
}}
for id in ids {{
    let row = {READ};
    return Ok(())
}}
let first = {READ};
let second = {READ.replace("bind(id)", "bind(other)")};
let third = {READ};
refresh();
let fourth = {READ};
let last = {READ.replace("fetch_one(pool)", "fetch_one(other)")};"""
        self.assertEqual(scan(body), [])

    def test_skip_ordinary_queries_and_unrelated_awaits(self):
        with patch.object(q, "_run_scanner") as run:
            self.assertEqual(scan(f"let row = {READ};\nlet tx = pool.begin().await?;\ntx.commit().await?;"), [])
            run.assert_not_called()

    def test_unpolled_future_in_loop_is_not_a_query(self):
        self.assertEqual(scan(f'for id in ids {{ let future = async {{ let x = {READ}; }}; }}'), [])
