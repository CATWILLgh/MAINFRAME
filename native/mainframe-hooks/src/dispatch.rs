//! Only skip a callback whose installed policy still matches this build.
//! Ambiguous inputs use the original interpreter and unmodified input bytes.
use super::{matches_source, selection, BRIDGE, DETECTOR, HOOK, INPUT_LIMIT};
use std::env;
use std::ffi::OsStr;
use std::io::{self, Read, Write};
use std::path::Path;
use std::process::{Command, ExitCode, Stdio};

const ZCODE: &[u8] = include_bytes!("../../../installer/zcode_hook.py");
const REMINDER: &[u8] = include_bytes!("../../../installer/codex_skill_reminder.py");

macro_rules! detector {
    ($name:literal) => {
        (
            concat!("detectors/mainframe-", $name, ".py"),
            include_bytes!(concat!("../../../hooks/mainframe-", $name, ".py")) as &[u8],
        )
    };
}

type Source = (&'static str, &'static [u8]);
const SHELL: &[Source] = &[
    detector!("secret-access"),
    detector!("rg-short-replace"),
    detector!("destructive-operations"),
    detector!("commit-secrets"),
];
const SKILLS: &[Source] = &[("skill_reminder.py", REMINDER), detector!("skill-reminder")];
const TODO: &[Source] = &[detector!("todo-limits")];
const FALLOW: &[Source] = &[detector!("fallow-quality")];
const SELECTION: &[Source] = &[("detectors/mainframe-subagent-selection.py", DETECTOR)];

fn matches(root: &Path, sources: &[Source]) -> bool {
    sources
        .iter()
        .all(|(path, bytes)| matches_source(&root.join(path), bytes))
}

pub(super) fn compatible(product: &OsStr, root: &Path) -> bool {
    (if product == "codex" {
        matches_source(&root.join("bridge.py"), BRIDGE)
            && matches(root, SELECTION)
            && matches(root, SKILLS)
            && matches(root, FALLOW)
    } else if product == "zcode" {
        matches_source(&root.join("bridge.py"), ZCODE)
    } else {
        return false;
    }) && matches(root, SHELL)
        && matches(root, TODO)
}

fn current(root: &Path, name: &str, codex: bool) -> bool {
    // -B still permits loading an existing bytecode cache.
    if env::var_os("PYTHONPYCACHEPREFIX").is_some()
        || root
            .join("detectors/__pycache__")
            .try_exists()
            .unwrap_or(true)
    {
        return false;
    }
    let skills = || !root.join("__pycache__").try_exists().unwrap_or(true) && matches(root, SKILLS);
    match name {
        HOOK => codex && matches(root, SELECTION),
        "mainframe-skill-reminder" => codex && skills(),
        "mainframe-before-shell" => matches(root, SHELL) && (!codex || skills()),
        "mainframe-pre-shell" => matches(root, SHELL),
        "mainframe-todo-limits" => matches(root, TODO),
        "mainframe-fallow-quality" => codex && matches(root, FALLOW),
        _ => false,
    }
}

pub(super) fn run(
    product: &str,
    python: &OsStr,
    bridge: &Path,
    name: &str,
    state: &OsStr,
    override_cwd: bool,
) -> io::Result<ExitCode> {
    let codex = product == "codex";
    let root = bridge.parent().unwrap_or(Path::new("."));
    let disabled = root.join(format!(".disabled-{name}"));
    if state.is_empty() || disabled.exists() || !bridge.is_file() {
        return Ok(ExitCode::SUCCESS);
    }
    let mut canonical = Command::new(python);
    canonical
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg(bridge)
        .arg(name)
        .arg(state);
    if override_cwd {
        canonical.arg("--tool-cwd-override");
    }
    let expected = if codex { BRIDGE } else { ZCODE };
    // Python-only edits and changed bridges own the stream and its size limit.
    let status = if matches!(name, "mainframe-post-edit" | "mainframe-code-quality")
        || !matches_source(bridge, expected)
    {
        canonical.status()?
    } else {
        let limit = if matches!(
            name,
            "mainframe-todo-limits" | "mainframe-fallow-quality" | "mainframe-commit-checkpoint"
        ) {
            4 * 1024 * 1024
        } else {
            INPUT_LIMIT
        };
        let mut input = Vec::new();
        io::stdin()
            .lock()
            .take(limit as u64 + 1)
            .read_to_end(&mut input)?;
        if disabled.exists() || input.len() > limit {
            return Ok(ExitCode::SUCCESS);
        }
        // ZCode refreshes its session root TTL on a Bash event, even on a clean command.
        let refresh = !codex
            && matches!(name, "mainframe-pre-shell" | "mainframe-before-shell")
            && Path::new(state)
                .join("events.sqlite3")
                .try_exists()
                .unwrap_or(true);
        let response = if name == HOOK {
            selection(&input)
        } else if !refresh && super::neutral::silent(product, name, &input) {
            Some(&[][..])
        } else {
            None
        };
        if let Some(bytes) = response {
            if current(root, name, codex) {
                io::stdout().lock().write_all(bytes)?;
                return Ok(ExitCode::SUCCESS);
            }
        }
        let mut child = canonical.stdin(Stdio::piped()).spawn()?;
        let write = child.stdin.take().expect("piped stdin").write_all(&input);
        let status = child.wait()?;
        if let Err(error) = write {
            if error.kind() != io::ErrorKind::BrokenPipe {
                return Err(error);
            }
        }
        status
    };
    Ok(if status.success() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    })
}
