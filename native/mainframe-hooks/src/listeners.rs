use std::path::{Path, PathBuf};

#[derive(Debug, PartialEq, Eq, PartialOrd, Ord)]
pub(crate) struct Listener {
    pub cwd: PathBuf,
    pub port: u16,
    pub kind: &'static str,
}

#[cfg(target_os = "linux")]
#[path = "listeners/linux.rs"]
mod os;
#[cfg(target_os = "macos")]
#[path = "listeners/macos.rs"]
mod os;

use std::io::ErrorKind;
use std::time::{Duration, Instant};

const MAX_RESULTS: usize = 4;
const MAX_PIDS: usize = 4096;
#[cfg(target_os = "linux")]
const MAX_FDS: usize = 256;

#[derive(PartialEq, Eq)]
struct Identity {
    exe: PathBuf,
    parent: i32,
    start: u64,
}

fn same_worktree(root: &Path, cwd: &Path) -> bool {
    if !cwd.starts_with(root) {
        return false;
    }
    for directory in cwd.ancestors().take(32) {
        if directory == root {
            return true;
        }
        if directory.file_name().is_some_and(|name| name == ".git") {
            return false;
        }
        // A linked worktree uses a file, a regular checkout a directory.
        if !matches!(directory.join(".git").symlink_metadata(), Err(e) if e.kind() == ErrorKind::NotFound)
        {
            return false;
        }
    }
    false
}

fn python(exe: &str) -> bool {
    let lower = exe.to_ascii_lowercase();
    lower.strip_prefix("python").is_some_and(|s| {
        s.is_empty()
            || (s.starts_with(|c: char| c.is_ascii_digit())
                && s.bytes().all(|b| b.is_ascii_digit() || b == b'.'))
    })
}

fn basename(path: &str) -> &str {
    path.rsplit('/').next().unwrap_or("")
}

fn go_build(exe: &Path) -> bool {
    let Some(parent) = exe
        .parent()
        .and_then(Path::file_name)
        .and_then(|n| n.to_str())
    else {
        return false;
    };
    // Recent go run uses GOCACHE/<prefix>/<sha256>-d/<name>; older Go uses
    // .../go-build<digits>/bNNN/exe/<name>. Both still require the go run parent.
    if let Some(hash) = parent.strip_suffix("-d") {
        return hash.len() == 64 && hash.bytes().all(|b| b.is_ascii_hexdigit());
    }
    parent == "exe"
        && exe.components().any(|c| {
            c.as_os_str()
                .to_str()
                .and_then(|v| v.strip_prefix("go-build"))
                .is_some_and(|v| !v.is_empty() && v.bytes().all(|b| b.is_ascii_digit()))
        })
}

// Accept only switches with known launch semantics. An unrecognized token may
// choose another project, content directory, configuration, or application.
fn launch_options(mut args: &[&str], switches: &[&str], network_options: &[&str]) -> bool {
    while let Some((&arg, rest)) = args.split_first() {
        args = rest;
        if switches.contains(&arg) {
            continue;
        }
        let (name, value) = arg
            .split_once('=')
            .map_or((arg, None), |(k, v)| (k, Some(v)));
        if !network_options.contains(&name) {
            return false;
        }
        // Vite accepts a bare --host to listen on all interfaces.
        if name == "--host" && value.is_none() && args.first().is_none_or(|v| v.starts_with('-')) {
            continue;
        }
        let value = match value {
            Some(v) => v,
            None => {
                let Some((&v, tail)) = args.split_first() else {
                    return false;
                };
                args = tail;
                v
            }
        };
        let valid = if matches!(name, "-p" | "--port") {
            value.parse::<u16>().is_ok()
        } else {
            value == "localhost" || value.parse::<std::net::IpAddr>().is_ok()
        };
        if !valid {
            return false;
        }
    }
    true
}

fn python_launch(args: &[&str]) -> Option<&'static str> {
    let start = args
        .iter()
        .position(|v| !matches!(*v, "-u" | "-B" | "-I" | "-E" | "-s" | "-S"))?;
    let args = &args[start..];
    match args {
        ["-m", "http.server", rest @ ..] => {
            let rest = match rest {
                [port, rest @ ..] if port.parse::<u16>().is_ok() => rest,
                _ => rest,
            };
            launch_options(rest, &[], &["--bind", "-b"]).then_some("Python http.server")
        }
        [script, "runserver", rest @ ..] if basename(script) == "manage.py" => {
            let rest = match rest {
                [bind, rest @ ..]
                    if bind.parse::<u16>().is_ok()
                        || bind.parse::<std::net::SocketAddr>().is_ok() =>
                {
                    rest
                }
                _ => rest,
            };
            launch_options(rest, &["--noreload", "--nothreading", "--ipv6", "-6"], &[])
                .then_some("Django runserver")
        }
        ["-m", "flask", "run", rest @ ..] | ["flask", "run", rest @ ..] => flask(rest),
        [script, "run", rest @ ..] if basename(script) == "flask" => flask(rest),
        ["-m", "uvicorn" | "uvicorn.main", rest @ ..] => uvicorn(rest),
        [script, rest @ ..] if basename(script) == "uvicorn" => uvicorn(rest),
        _ => None,
    }
}

fn flask(rest: &[&str]) -> Option<&'static str> {
    launch_options(
        rest,
        &["--reload", "--no-reload", "--debug", "--no-debug"],
        &["--host", "--port", "-p"],
    )
    .then_some("Flask dev server")
}

fn uvicorn(rest: &[&str]) -> Option<&'static str> {
    let target = rest.iter().position(|s| {
        s.split_once(':').is_some_and(|(module, attr)| {
            [module, attr].iter().all(|v| {
                !v.is_empty()
                    && v.bytes()
                        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.'))
            })
        })
    })?;
    let options =
        |args: &[&str]| launch_options(args, &["--reload", "--factory"], &["--host", "--port"]);
    (rest.contains(&"--reload") && options(&rest[..target]) && options(&rest[target + 1..]))
        .then_some("Uvicorn reload")
}

fn kind(exe: &str, argv: &[&str]) -> Option<&'static str> {
    let args = argv.get(1..)?;
    if python(exe) {
        return python_launch(args);
    }
    if !matches!(exe, "node" | "nodejs") {
        return None;
    }
    let (script, args) = args.split_first()?;
    let network = &["--host", "--port", "-p", "--hostname", "-H"];
    match (basename(script), args) {
        ("vite" | "vite.js", args) => {
            let args = match args {
                ["dev" | "serve", rest @ ..] => rest,
                _ => args,
            };
            launch_options(args, &["--strictPort", "--open", "--force"], network)
                .then_some("Vite dev server")
        }
        ("next", ["dev", rest @ ..]) => {
            launch_options(rest, &["--turbo", "--turbopack", "--webpack"], network)
                .then_some("Next.js dev server")
        }
        ("astro" | "astro.js", ["dev", rest @ ..]) => {
            launch_options(rest, &["--open"], network).then_some("Astro dev server")
        }
        ("webpack" | "webpack.js", ["serve", rest @ ..]) => {
            launch_options(rest, &["--hot", "--open"], network).then_some("webpack dev server")
        }
        ("react-scripts" | "react-scripts.js", ["start"]) => Some("React dev server"),
        ("ng" | "ng.js", ["serve", rest @ ..]) => {
            launch_options(rest, &["--open"], network).then_some("Angular dev server")
        }
        _ => None,
    }
}
fn debugging(args: &[&str]) -> bool {
    args.iter()
        .any(|a| a.starts_with("--inspect") || matches!(*a, "--debug-brk" | "--debug-port"))
}

fn watch_script<'a>(exe: &str, args: &'a [&str]) -> Option<&'a str> {
    let [_, "--watch", script, rest @ ..] = args else {
        return None;
    };
    (matches!(exe, "node" | "nodejs")
        && !script.starts_with('-')
        && Path::new(script)
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| matches!(e, "js" | "cjs" | "mjs" | "ts" | "cts" | "mts"))
        && launch_options(rest, &[], &["--host", "--port", "-p"]))
    .then_some(*script)
}

fn local_entry(root: &Path, cwd: &Path, entry: &str) -> bool {
    let path = cwd.join(entry);
    if !path.starts_with(root)
        || path
            .components()
            .any(|c| c == std::path::Component::ParentDir)
    {
        return false;
    }
    let Ok(path) = path.canonicalize() else {
        return false;
    };
    if !path.starts_with(root) {
        return false;
    }
    let dir = if path.is_dir() {
        Some(path.as_path())
    } else {
        path.parent()
    };
    dir.is_some_and(|d| same_worktree(root, d))
}

fn local_go(args: &[&str], root: &Path, cwd: &Path) -> bool {
    let [_, "run", package, rest @ ..] = args else {
        return false;
    };
    (*package == "." || package.starts_with("./") || package.ends_with(".go"))
        && local_entry(root, cwd, package)
        && launch_options(rest, &[], &["--host", "--port", "-p"])
}

fn argv_fields(bytes: &[u8]) -> Option<Vec<&str>> {
    bytes
        .strip_suffix(&[0])?
        .split(|b| *b == 0)
        .map(std::str::from_utf8)
        .collect::<Result<_, _>>()
        .ok()
}

#[cfg(any(target_os = "linux", target_os = "macos"))]
fn launch(id: &Identity, pid: i32, exe: &str, cwd: &Path, root: &Path) -> Option<&'static str> {
    let is_go = go_build(&id.exe);
    let bytes = if is_go { Vec::new() } else { os::argv(pid)? };
    let args = if is_go {
        Vec::new()
    } else {
        argv_fields(&bytes)?
    };
    if let Some(kind) = kind(exe, &args) {
        if matches!(exe, "node" | "nodejs") && !local_entry(root, cwd, args.get(1)?) {
            return None;
        }
        if kind == "Django runserver"
            && !args
                .iter()
                .any(|s| basename(s) == "manage.py" && local_entry(root, cwd, s))
        {
            return None;
        }
        return Some(kind);
    }
    let node = matches!(exe, "node" | "nodejs") && !debugging(&args);
    if watch_script(exe, &args).is_some_and(|s| local_entry(root, cwd, s)) {
        return Some("Node watch");
    }
    if !is_go && !node {
        return None;
    }
    // A Next.js or Node watch launcher can hand the listener to a child.
    // Require a dev-mode parent in the same directory and its matching worker.
    let parent = os::identity(id.parent)?;
    let parent_exe = parent.exe.file_name()?.to_str()?;
    if (is_go && parent_exe != "go")
        || (node && !matches!(parent_exe, "node" | "nodejs"))
        || os::cwd(id.parent).as_deref() != Some(cwd)
    {
        return None;
    }
    let parent_bytes = os::argv(id.parent)?;
    let parent_args = argv_fields(&parent_bytes)?;
    let next_worker = args
        .first()
        .is_some_and(|a| a.starts_with("next-server (v"))
        || args.get(1).is_some_and(|s| {
            s.ends_with("/next/dist/server/lib/start-server.js") && local_entry(root, cwd, s)
        });
    let label = if is_go && local_go(&parent_args, root, cwd) {
        "Go run"
    } else if node
        && next_worker
        && kind(parent_exe, &parent_args) == Some("Next.js dev server")
        && local_entry(root, cwd, parent_args.get(1)?)
    {
        "Next.js dev server"
    } else if node
        && watch_script(parent_exe, &parent_args)
            .is_some_and(|s| args.get(1) == Some(&s) && local_entry(root, cwd, s))
    {
        "Node watch"
    } else {
        return None;
    };
    (os::identity(id.parent) == Some(parent)).then_some(label)
}

#[cfg(any(target_os = "linux", target_os = "macos"))]
pub(crate) fn observe(root: &Path) -> Vec<Listener> {
    let deadline = Instant::now() + Duration::from_millis(100);
    let mut listeners = Vec::new();
    let mut sockets = os::Sockets::default();
    for pid in os::pids() {
        if Instant::now() >= deadline || listeners.len() >= MAX_RESULTS {
            break;
        }
        let Some(id) = os::identity(pid) else {
            continue;
        };
        let Some(exe) = id.exe.file_name().and_then(|name| name.to_str()) else {
            continue;
        };
        let go = go_build(&id.exe);
        if !go && !python(exe) && !matches!(exe, "node" | "nodejs") {
            continue;
        }
        let Some(cwd) = os::cwd(pid).filter(|cwd| same_worktree(root, cwd)) else {
            continue;
        };
        let Some(kind) = launch(&id, pid, exe, &cwd, root) else {
            continue;
        };
        let Some(port) = sockets.port(pid, deadline) else {
            continue;
        };
        // NODE_OPTIONS can enable the default inspector without a visible flag.
        // Do not turn its conventional port into an application-server hint.
        if port == 9229 && matches!(exe, "node" | "nodejs") {
            continue;
        }
        // A process can exit and its numeric PID be reused between separate OS reads.
        if os::identity(pid) == Some(id) && os::cwd(pid).as_ref() == Some(&cwd) {
            let listener = Listener { cwd, port, kind };
            if !listeners.contains(&listener) {
                listeners.push(listener);
            }
        }
    }
    listeners.sort();
    listeners
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
pub(crate) fn observe(_root: &Path) -> Vec<Listener> {
    Vec::new()
}

#[cfg(all(test, any(target_os = "linux", target_os = "macos")))]
#[path = "listeners/tests.rs"]
mod tests;
