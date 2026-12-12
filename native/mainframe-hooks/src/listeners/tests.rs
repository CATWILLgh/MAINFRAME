use super::*;
use std::fs;
use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};

struct Fixture {
    root: PathBuf,
    children: Vec<Child>,
}

impl Drop for Fixture {
    fn drop(&mut self) {
        unsafe extern "C" {
            fn kill(pid: i32, signal: i32) -> i32;
        }
        for child in &mut self.children {
            if matches!(child.try_wait(), Ok(None)) {
                // Each fixture was spawned in a new OS group. While its direct
                // child is alive, this PGID cannot be recycled. Include workers.
                unsafe { kill(-(child.id() as i32), 9) };
                let _ = child.wait();
            }
        }
        let _ = fs::remove_dir_all(&self.root);
    }
}

impl Fixture {
    fn new(label: &str) -> Self {
        let root = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("mainframe-{label}-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        Self {
            root,
            children: Vec::new(),
        }
    }

    fn serve(&mut self, cwd: &Path) -> u16 {
        self.start(
            cwd,
            "python3",
            &["-u", "-m", "http.server", "0", "--bind", "127.0.0.1"],
        )
    }

    fn start(&mut self, cwd: &Path, executable: &str, args: &[&str]) -> u16 {
        use std::os::unix::process::CommandExt;
        let child = Command::new(executable)
            .process_group(0)
            .env_remove("NODE_OPTIONS")
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .args(args)
            .current_dir(cwd)
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        self.children.push(child);
        let stdout = self.children.last_mut().unwrap().stdout.take().unwrap();
        let (send, receive) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let mut line = String::new();
            if BufReader::new(stdout).read_line(&mut line).is_ok() {
                let _ = send.send(line);
            }
        });
        let line = receive
            .recv_timeout(Duration::from_secs(5))
            .expect("fixture startup deadline");
        line.split(" port ")
            .nth(1)
            .unwrap_or_else(|| panic!("missing listener: {line}"))
            .split_whitespace()
            .next()
            .unwrap()
            .parse()
            .unwrap()
    }
}

#[test]
fn identifies_development_commands_from_executable_and_argument_positions() {
    for (exe, args, expected) in [
        (
            "node",
            vec!["node", "/app/node_modules/.bin/vite", "--host"],
            Some("Vite dev server"),
        ),
        ("node", vec!["node", "vite", "--debug", "preview"], None),
        (
            "node",
            vec!["node", "vite", "--port", "4100", "../other"],
            None,
        ),
        (
            "node",
            vec!["node", "vite", "--config=../other/vite.js"],
            None,
        ),
        ("node", vec!["node", "vite", "-c../other/vite.js"], None),
        ("node", vec!["node", "next", "dev", "/outside"], None),
        (
            "python3",
            vec![
                "python3",
                "-m",
                "uvicorn",
                "module:app",
                "--app-dir=../other",
                "--reload",
            ],
            None,
        ),
        (
            "python3",
            vec!["python3", "-m", "http.server", "--dir=../other"],
            None,
        ),
        ("node", vec!["node", "next", "dev", "--inspect=0"], None),
        ("node", vec!["node", "next", "dev", "--inspect-brk"], None),
        (
            "node",
            vec!["node", "/app/node_modules/.bin/next", "dev"],
            Some("Next.js dev server"),
        ),
        (
            "node",
            vec!["node", "/app/node_modules/.bin/next", "start"],
            None,
        ),
        (
            "python3.12",
            vec!["python3", "-m", "uvicorn", "app:api", "--reload"],
            Some("Uvicorn reload"),
        ),
        ("python3", vec!["python3", "-m", "uvicorn", "app:api"], None),
        ("python3", vec!["python3", "-c", "-m", "http.server"], None),
        (
            "python3",
            vec!["python3", "-m", "http.server", "--directory", "/outside"],
            None,
        ),
        ("bash", vec!["node", "vite"], None),
    ] {
        assert_eq!(kind(exe, &args), expected, "{exe} {args:?}");
    }
}

#[test]
fn reports_only_live_development_listeners_in_this_worktree() {
    let mut fixture = Fixture::new("listeners");
    let root = fixture.root.clone();
    let project = root.join("project");
    let nested = project.join("another-tree");
    let child = project.join("app with spaces");
    fs::create_dir_all(&nested).unwrap();
    fs::write(nested.join(".git"), "gitdir: ../nested-worktree").unwrap();
    fs::create_dir(project.join(".git")).unwrap();
    fs::create_dir(&child).unwrap();
    fixture.serve(&nested);
    fixture.serve(&root);
    fixture.start(
        &child,
        "python3",
        &[
            "-u",
            "-c",
            concat!(
                "import socket,time; s=socket.socket(); s.bind(('127.0.0.1',0)); ",
                "s.listen(); print('fixture port',s.getsockname()[1]); time.sleep(20)"
            ),
        ],
    );
    let port = fixture.serve(&child);
    assert_eq!(
        observe(&project),
        vec![Listener {
            cwd: child,
            port,
            kind: "Python http.server"
        }]
    );
    let server = fixture.children.last_mut().unwrap();
    server.kill().unwrap();
    server.wait().unwrap();
    assert!(observe(&project).is_empty());
}
#[test]
fn observes_concurrent_frontend_and_backend_and_excludes_an_inspector_only_process() {
    let mut fixture = Fixture::new("simultaneous-listeners");
    let root = fixture.root.clone();
    let web = root.join("frontend");
    let api = root.join("backend");
    let debug = root.join("debug");
    fs::create_dir(root.join(".git")).unwrap();
    fs::create_dir_all(web.join("node_modules/vite/bin")).unwrap();
    fs::create_dir(&api).unwrap();
    fs::create_dir(&debug).unwrap();
    // Two real HTTP servers with different response bodies. The frontend script
    // provides the Vite CLI's argv shape, without installing framework packages.
    let server = |body: &str| {
        format!(
            r#"
const server = require('node:http').createServer((req, res) => res.end({body:?}));
server.listen(0, '127.0.0.1', () => console.log('fixture port', server.address().port));
"#
        )
    };
    fs::write(
        web.join("node_modules/vite/bin/vite.js"),
        server("<h1>frontend</h1>"),
    )
    .unwrap();
    fs::write(api.join("api.cjs"), server(r#"{"api":true}"#)).unwrap();
    fs::write(
        debug.join("next"),
        r#"
const inspector = require('node:inspector');
inspector.open(0, '127.0.0.1');
console.log('fixture port', new URL(inspector.url()).port);
setInterval(() => {}, 60000);
"#,
    )
    .unwrap();
    fs::write(
        debug.join("vite"),
        r#"
const first = require('node:net').createServer(), second = require('node:net').createServer();
first.listen(0, '127.0.0.1', () => second.listen(0, '127.0.0.1', () =>
    console.log('fixture port', second.address().port)));
"#,
    )
    .unwrap();
    // A matching basename and local cwd cannot attribute a launcher from another tree.
    let other = root.join("other");
    fs::create_dir_all(other.join(".git")).unwrap();
    let external = other.join("vite.js");
    fs::write(&external, server("unrelated")).unwrap();
    fixture.start(&web, "node", &[external.to_str().unwrap()]);
    fixture.start(&debug, "node", &["vite"]);
    let web_port = fixture.start(&web, "node", &["node_modules/vite/bin/vite.js"]);
    let api_port = fixture.start(&api, "node", &["--watch", "api.cjs"]);
    fixture.start(&debug, "node", &["next", "dev", "--inspect=0"]);
    let mut expected = vec![
        Listener {
            cwd: web,
            port: web_port,
            kind: "Vite dev server",
        },
        Listener {
            cwd: api,
            port: api_port,
            kind: "Node watch",
        },
    ];
    expected.sort();
    assert_eq!(observe(&root), expected);
}

#[test]
fn attributes_next_worker_to_its_dev_launcher() {
    let mut fixture = Fixture::new("next-listener");
    let root = fixture.root.clone();
    let worker = "node_modules/next/dist/server/lib/start-server.js";
    fs::create_dir(root.join(".git")).unwrap();
    fs::create_dir_all(root.join(worker).parent().unwrap()).unwrap();
    fs::write(
        root.join("next"),
        format!(r#"require('node:child_process').fork({worker:?}, [], {{ silent: false }});"#),
    )
    .unwrap();
    fs::write(
        root.join(worker),
        r#"
process.title = 'next-server (v16.0.0)';
const server = require('node:http').createServer();
server.listen(0, '127.0.0.1', () => console.log('fixture port', server.address().port));
"#,
    )
    .unwrap();
    let port = fixture.start(&root, "node", &["next", "dev"]);
    fixture.start(&root, "node", &["next", "start"]);
    assert_eq!(
        observe(&root),
        vec![Listener {
            cwd: root.clone(),
            port,
            kind: "Next.js dev server"
        }]
    );
}

#[test]
fn rejects_content_and_launch_targets_in_another_linked_worktree() {
    let mut fixture = Fixture::new("listener-overrides");
    let primary = fixture.root.join("first");
    let other = fixture.root.join("second");
    fs::create_dir(&primary).unwrap();
    let git = |args: &[&str]| {
        assert!(Command::new("/usr/bin/git")
            .current_dir(&primary)
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("GIT_CONFIG_GLOBAL", "/dev/null")
            .env("GIT_CONFIG_NOSYSTEM", "1")
            .args([
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "user.name=fixture",
                "-c",
                "user.email=fixture@example.invalid"
            ])
            .args(args)
            .stdout(Stdio::null())
            .status()
            .unwrap()
            .success());
    };
    git(&["init", "-q"]);
    git(&["commit", "-q", "--allow-empty", "-m", "fixture"]);
    git(&[
        "worktree",
        "add",
        "-q",
        "--detach",
        other.to_str().unwrap(),
        "HEAD",
    ]);
    std::os::unix::fs::symlink(&other, primary.join("other-content")).unwrap();
    fs::write(primary.join("app.go"), "package main").unwrap();
    fs::write(other.join("app.go"), "package main").unwrap();
    fixture.start(
        &primary,
        "python3",
        &[
            "-u",
            "-m",
            "http.server",
            "0",
            "--bind",
            "127.0.0.1",
            "--directory",
            "other-content",
        ],
    );
    assert!(observe(&primary).is_empty());
    assert!(observe(&other).is_empty());
    assert!(local_go(&["go", "run", "app.go"], &primary, &primary));
    for args in [
        vec!["go", "run", "../second/app.go"],
        vec!["go", "run", "./other-content"],
        vec!["go", "run", "./other-content/app.go"],
        vec!["go", "run", ".", "--config", "../second/service.json"],
    ] {
        assert!(!local_go(&args, &primary, &primary));
    }
}
