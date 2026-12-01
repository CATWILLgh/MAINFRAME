use serde::Deserialize;
use serde_json::Value;
use std::collections::BTreeMap;
use std::env;
use std::ffi::OsStr;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::Path;
use std::process::{Command, ExitCode, Stdio};

const HOOK: &str = "mainframe-subagent-selection";
const INPUT_LIMIT: usize = 262_144;
const BRIDGE: &[u8] = include_bytes!("../../../installer/codex_hook.py");
const DETECTOR: &[u8] = include_bytes!("../../../hooks/mainframe-subagent-selection.py");
const MISSING_SELECTION: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/missing-selection"));
const INHERITED_FORK: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/inherited-fork"));

// Only accelerate the policy this binary was built and tested against.
// During updates (including independently updated Python files), run that
// installation's bridge with its original stdin and its own input limit.
fn matches_source(path: &Path, expected: &[u8]) -> bool {
    let Ok(meta) = fs::symlink_metadata(path) else {
        return false;
    };
    if !meta.is_file() || meta.len() != expected.len() as u64 {
        return false;
    }
    let Ok(file) = File::open(path) else {
        return false;
    };
    let mut contents = Vec::with_capacity(expected.len());
    file.take(expected.len() as u64 + 1)
        .read_to_end(&mut contents)
        .is_ok()
        && contents == expected
}

fn explicit(model: Option<&str>, effort: Option<&str>) -> bool {
    model.is_some_and(|id| id.is_ascii() && id.contains('-'))
        && matches!(
            effort,
            Some("low" | "medium" | "high" | "xhigh" | "max" | "ultra")
        )
}

// Keep the positive shortcut for richer host metadata as well. This path can
// only produce silence; malformed or ambiguous rejections go through Python.
fn ordinary_allow(input: &[u8]) -> bool {
    let Ok(event) = serde_json::from_slice::<Value>(input) else {
        return false;
    };
    let args = &event["tool_input"];
    event["hook_event_name"] == "PreToolUse"
        && event["tool_name"] == "collaborationspawn_agent"
        && args["fork_turns"] == "none"
        && explicit(args["model"].as_str(), args["reasoning_effort"].as_str())
}

// Only these flat string records qualify for a compiled denial. Derive rejects
// duplicate decision fields; typed extras reject numbers and nested values,
// including Python-incompatible number lengths. No custom JSON tokenizer.
#[derive(Deserialize)]
struct PlainEvent {
    hook_event_name: String,
    tool_name: String,
    tool_input: PlainSelection,
    #[serde(flatten)]
    _metadata: BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct PlainSelection {
    model: Option<String>,
    reasoning_effort: Option<String>,
    fork_turns: Option<String>,
    #[serde(flatten)]
    _other_arguments: BTreeMap<String, String>,
}

fn plain_response(input: &[u8]) -> Option<&'static [u8]> {
    // Bound the narrower second schema and defer unusual representations to
    // the bridge. All witness fields are plain JSON strings or absent/null.
    if input.len() > 8192 {
        return None;
    }
    let event: PlainEvent = serde_json::from_slice(input).ok()?;
    if event.hook_event_name != "PreToolUse" || event.tool_name != "collaborationspawn_agent" {
        return None;
    }
    let args = event.tool_input;
    let (Some(model), Some(effort)) = (args.model, args.reasoning_effort) else {
        return Some(MISSING_SELECTION);
    };
    if !explicit(Some(&model), Some(&effort)) {
        return None;
    }
    match args.fork_turns.as_deref() {
        Some("none") => Some(b""),
        None | Some("all") => Some(INHERITED_FORK),
        _ => None,
    }
}

fn run_selection(python: &OsStr, bridge: &Path, state: &OsStr) -> io::Result<ExitCode> {
    let root = bridge.parent().unwrap_or(Path::new("."));
    let disabled = root.join(format!(".disabled-{HOOK}"));
    if state.is_empty() || disabled.exists() || !bridge.is_file() {
        return Ok(ExitCode::SUCCESS);
    }
    let mut canonical = Command::new(python);
    canonical
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg(bridge)
        .arg(HOOK)
        .arg(state);
    let detectors = root.join("detectors");
    let detector = detectors.join(format!("{HOOK}.py"));
    let status = if !matches_source(bridge, BRIDGE) {
        canonical.status()?
    } else {
        let mut input = Vec::new();
        io::stdin()
            .lock()
            .take(INPUT_LIMIT as u64 + 1)
            .read_to_end(&mut input)?;
        // The Python bridge loads the detector after it receives the event.
        // Check the installed detector at the same point during an update.
        if input.len() > INPUT_LIMIT || disabled.exists() {
            return Ok(ExitCode::SUCCESS);
        }
        let response = plain_response(&input).or_else(|| ordinary_allow(&input).then_some(&[][..]));
        if let Some(bytes) = response {
            // Python -B disables bytecode writes but still loads existing
            // caches, whose executing policy may differ from the source.
            if env::var_os("PYTHONPYCACHEPREFIX").is_none()
                && !detectors.join("__pycache__").exists()
                && matches_source(&detector, DETECTOR)
            {
                io::stdout().lock().write_all(bytes)?;
                return Ok(ExitCode::SUCCESS);
            }
        }
        let mut child = canonical.stdin(Stdio::piped()).spawn()?;
        // Close the pipe before wait so the bridge can finish its bounded read.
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

fn main() -> io::Result<ExitCode> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    match args.as_slice() {
        [version] if version == "--version" => {
            println!("mainframe-hooks {}", env!("CARGO_PKG_VERSION"));
            Ok(ExitCode::SUCCESS)
        }
        [mode, python, bridge, state] if mode == "codex-selection" => {
            run_selection(python, Path::new(bridge), state)
        }
        _ => Ok(ExitCode::FAILURE),
    }
}
