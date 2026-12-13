use serde_json::Value;
use std::path::{Component, Path};

// The caller checks the installed policy sources and guards ZCode's session
// root database before using a silent result.
pub(super) fn silent(product: &str, name: &str, input: &[u8]) -> bool {
    let Ok(data) = serde_json::from_slice::<Value>(input) else {
        return false;
    };
    let Value::Object(data) = data else {
        return false;
    };
    let field = |snake, camel| match (product, data.get(snake), data.get(camel)) {
        ("codex", value, _) => value,
        ("zcode", Some(value), None) | ("zcode", None, Some(value)) => Some(value),
        _ => None,
    };
    let event = field("hook_event_name", "hookEventName").and_then(Value::as_str);
    let tool = field("tool_name", "toolName").and_then(Value::as_str);
    let args = field("tool_input", "toolInput");
    // Let the bridge decide before even resolving a possible host fallback cwd.
    if product == "codex" && data.get("tool_target_is_remote") == Some(&Value::Bool(true)) {
        return false;
    }
    match (product, name, event, tool) {
        (
            "codex" | "zcode",
            "mainframe-pre-shell" | "mainframe-before-shell",
            Some("PreToolUse"),
            Some("Bash"),
        )
        | ("codex", "mainframe-skill-reminder", Some("PreToolUse"), Some("Bash")) => {
            command(args).is_some_and(ordinary_shell)
        }
        ("codex", "mainframe-skill-reminder", Some("PostToolUse"), Some("Bash")) => {
            reminder_has_no_read(command(args), data.get("tool_response"))
        }
        ("codex", "mainframe-todo-limits", Some("PreToolUse"), Some("apply_patch")) => patch(args)
            .is_some_and(|patch| {
                patch.starts_with("*** Begin Patch")
                    && !patch.contains(".docs")
                    && cwd_outside_docs(data.get("cwd"))
            }),
        ("zcode", "mainframe-todo-limits", Some("PreToolUse"), Some("Write" | "Edit")) => {
            zcode_todo_outside_docs(args, data.get("cwd"))
        }
        (
            "codex",
            "mainframe-fallow-quality",
            Some(event @ ("PreToolUse" | "PostToolUse")),
            Some("apply_patch"),
        ) => patch(args).is_some_and(|patch| {
            (event == "PreToolUse" && !patch.contains("\n*** Add File:"))
                || (event == "PostToolUse"
                    && data
                        .get("tool_response")
                        .and_then(|response| response.get("isError"))
                        == Some(&Value::Bool(true)))
                || no_fallow_suffix(patch)
        }),
        _ => false,
    }
}

fn command(args: Option<&Value>) -> Option<&str> {
    args?.get("command")?.as_str()
}

fn patch(args: Option<&Value>) -> Option<&str> {
    let args = args?;
    args.as_str().or_else(|| {
        ["patch", "input", "text", "command"]
            .iter()
            .find_map(|key| args.get(key).and_then(Value::as_str))
    })
}

fn literal_path(word: &str) -> bool {
    !word.is_empty()
        && !word.starts_with('-')
        && word
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"._/-".contains(&byte))
}

fn digits(part: &str) -> bool {
    !part.is_empty() && part.bytes().all(|byte| byte.is_ascii_digit())
}

fn sed_print_range(word: &str) -> bool {
    let Some(range) = word
        .strip_prefix('\'')
        .and_then(|word| word.strip_suffix("p'"))
    else {
        return false;
    };
    match range.split_once(',') {
        Some((first, last)) => digits(first) && digits(last),
        None => digits(range),
    }
}

fn ordinary_git(subcommand: &str, args: &[&str]) -> bool {
    let mut args = args.iter().copied();
    while let Some(flag) = args.next() {
        if flag == "--" {
            return args.next().is_some_and(literal_path) && args.all(literal_path);
        }
        let recognized = match subcommand {
            "status" => matches!(
                flag,
                "-s" | "-b"
                    | "-sb"
                    | "-bs"
                    | "-uno"
                    | "--short"
                    | "--branch"
                    | "--porcelain"
                    | "--porcelain=v1"
                    | "--porcelain=v2"
                    | "--untracked-files=no"
            ),
            "diff" => matches!(
                flag,
                "--stat"
                    | "--shortstat"
                    | "--numstat"
                    | "--name-only"
                    | "--name-status"
                    | "--check"
                    | "--cached"
                    | "--staged"
            ),
            "log" => match flag {
                "--oneline" | "--decorate" | "--stat" => true,
                "-n" => args.next().is_some_and(digits),
                _ => flag.strip_prefix('-').is_some_and(digits),
            },
            _ => return false,
        };
        if !recognized {
            return false;
        }
    }
    true
}

fn ordinary_shell(command: &str) -> bool {
    // Exclude separate shell segments, expansion, wrappers and quoting other
    // than sed's numeric print range. The suffixes can match Python's rm and
    // commit hints even when they appear in operands.
    if command.len() > 4096 {
        return false;
    }
    let command = command.trim_end_matches('\n');
    let command = command.trim_matches([' ', '\t']);
    if command.is_empty() || command.contains('\n') {
        return false;
    }
    let words: Vec<_> = command
        .split([' ', '\t'])
        .filter(|word| !word.is_empty())
        .collect();
    if words
        .iter()
        .any(|word| word.ends_with("rm") || word.ends_with("commit"))
    {
        return false;
    }
    match words.as_slice() {
        ["git", subcommand @ ("status" | "diff" | "log"), args @ ..] => {
            ordinary_git(subcommand, args)
        }
        ["rg", "--files", paths @ ..] => paths.iter().copied().all(literal_path),
        ["pwd"] => true,
        ["ls", args @ ..] => args.iter().all(|arg| {
            literal_path(arg) || matches!(*arg, "-a" | "-l" | "-la" | "-al" | "-A" | "-lh")
        }),
        ["cat" | "/bin/cat", first, rest @ ..] => {
            literal_path(first) && rest.iter().all(|word| literal_path(word))
        }
        ["head" | "tail", "-n", count, first, rest @ ..] => {
            digits(count) && literal_path(first) && rest.iter().all(|word| literal_path(word))
        }
        ["head" | "tail", first, rest @ ..] => {
            literal_path(first) && rest.iter().all(|word| literal_path(word))
        }
        ["sed", "-n", range, first, rest @ ..] => {
            sed_print_range(range)
                && literal_path(first)
                && rest.iter().all(|word| literal_path(word))
        }
        _ => false,
    }
}

fn reminder_has_no_read(command: Option<&str>, response: Option<&Value>) -> bool {
    let Some(command) = command else {
        return false;
    };
    // For a string response Python still considers an attempted read. Only
    // explicit errors and definitely nonzero integer exits count here.
    let failed = response.is_some_and(|response| {
        response.get("isError") == Some(&Value::Bool(true))
            || response
                .get("exit_code")
                .and_then(Value::as_i64)
                .is_some_and(|code| code != 0)
    });
    failed
        || (command.is_ascii()
            && !command
                .split(|c: char| !c.is_ascii_alphanumeric() && c != '_')
                .any(|word| matches!(word, "cat" | "sed" | "head" | "tail" | "rg")))
}

fn outside_docs(path: &Path) -> bool {
    !path.components().any(|part| {
        part == Component::ParentDir || matches!(part, Component::Normal(name) if name == ".docs")
    })
}

fn cwd_outside_docs(cwd: Option<&Value>) -> bool {
    let Some(cwd) = cwd.and_then(Value::as_str).map(Path::new) else {
        return false;
    };
    // Python resolves cwd before inspecting its components. Only use the
    // lexical answer when canonicalization agrees, including its spelling.
    cwd.is_absolute()
        && outside_docs(cwd)
        && cwd
            .canonicalize()
            .is_ok_and(|resolved| resolved == cwd && resolved.is_dir())
}

fn zcode_todo_outside_docs(args: Option<&Value>, cwd: Option<&Value>) -> bool {
    let Some(args) = args else {
        return false;
    };
    let mut paths = ["file_path", "filePath", "path"]
        .into_iter()
        .filter_map(|key| args.get(key));
    let Some(path) = paths
        .next()
        .and_then(Value::as_str)
        .filter(|path| !path.is_empty())
    else {
        return false;
    };
    let path = Path::new(path);
    paths.next().is_none() && outside_docs(path) && (path.is_absolute() || cwd_outside_docs(cwd))
}

fn no_fallow_suffix(patch: &str) -> bool {
    if !patch.is_ascii() {
        return false;
    }
    // Any header or move with a recognized suffix must contain this byte
    // sequence. A match anywhere is enough to defer to Python's parser.
    let patch = patch.to_ascii_lowercase();
    ![
        ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte",
    ]
    .into_iter()
    .any(|suffix| patch.contains(suffix))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn shortcut(product: &str, name: &str, data: Value) -> bool {
        silent(product, name, &serde_json::to_vec(&data).unwrap())
    }

    #[test]
    fn ordinary_commands_skip_pre_shell_and_reminders() {
        for command in [
            "git status --short",
            "git status -sb -- src/file.rs README.md",
            "git diff --stat",
            "git diff -- src/file.rs",
            "git diff --cached --stat -- a/b c",
            "git log",
            "git log -n 10 --oneline",
            "git log --oneline -5 -- README.md",
            "rg --files",
            "rg --files src tests",
            "cat README.md",
            "sed -n '1,120p' src/main.rs",
            "head -n 40 src/file.py",
            "tail Cargo.lock",
            "pwd",
            "ls -la",
        ] {
            let data = json!({
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": command}
            });
            for name in [
                "mainframe-pre-shell",
                "mainframe-before-shell",
                "mainframe-skill-reminder",
            ] {
                assert!(shortcut("codex", name, data.clone()), "{command}: {name}");
            }
            assert!(shortcut("zcode", "mainframe-pre-shell", data), "{command}");
        }
    }

    #[test]
    fn ambiguous_commands_and_recognized_operations_use_python() {
        for command in [
            "git commit -n",
            "git push -- src",
            "git status -- ./rm",
            "git diff -- git commit",
            "git status -- 'README.md'",
            "git diff -- --output=changes",
            "git diff --",
            "git diff -- src; git reset --hard",
            "git log -n",
            "git log -n $N",
            "git log -2 | head",
            "git log --format=%s",
            "rg --files -nr replacement",
            "rg --files -r",
            "rg --files *.rs",
            "rg --files src && mainframe-secret get KEY",
            "git reset --hard",
            "pwd; git reset --hard",
            "pwd\ngit reset --hard",
            "cat /tmp/git commit",
            "cat ./rm",
            "cat $FILE",
            "cat `pwd`",
            "cat x*",
            "cat файл.txt",
            "sed -n '1,3p;w output' file",
            "rg a -r b",
            "bash -c 'git status'",
            "ssh remote 'git status'",
            "cargo test",
            "mainframe-secret list",
        ] {
            let data = json!({
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": command}
            });
            assert!(
                !shortcut("codex", "mainframe-before-shell", data),
                "{command}"
            );
        }
        assert!(!ordinary_shell(&format!(
            "{}git diff -- commit.txt",
            " ".repeat(100_000)
        )));
    }

    #[test]
    fn post_reminders_preserve_attempted_reads_and_subagent_events() {
        let classify = |command, response| {
            shortcut(
                "codex",
                "mainframe-skill-reminder",
                json!({
                    "hook_event_name": "PostToolUse",
                    "tool_name": "Bash",
                    "tool_input": {"command": command},
                    "tool_response": response
                }),
            )
        };
        assert!(classify("git status", json!({"exit_code": 0})));
        assert!(classify("cat src/main.rs", json!({"exit_code": 1})));
        assert!(classify("cat src/main.rs", json!({"isError": true})));
        assert!(!classify(
            "cat src/main.rs",
            json!({"exit_code": 0, "isError": 1})
        ));
        assert!(!classify("cat SKILL.md", json!("read attempted")));
        assert!(!classify("sh -c 'head SKILL.md'", json!({"exit_code": 0})));
        assert!(!silent(
            "codex",
            "mainframe-skill-reminder",
            br#"{"hook_event_name":"PostToolUse","tool_name":"Bash","tool_input":{"command":"cat SKILL.md"},"tool_response":{"exit_code":-0}}"#,
        ));
        assert!(!shortcut(
            "codex",
            "mainframe-skill-reminder",
            json!({"hook_event_name": "SubagentStart"}),
        ));
    }

    #[test]
    fn codex_edits_preserve_task_notes_and_fallow_capture() {
        let change = |event, patch| {
            json!({
                "hook_event_name": event,
                "tool_name": "apply_patch",
                "tool_input": {"patch": patch},
                "cwd": "/"
            })
        };
        let code = "*** Begin Patch\n*** Update File: src/main.rs\n*** End Patch";
        assert!(shortcut(
            "codex",
            "mainframe-todo-limits",
            change("PreToolUse", code)
        ));
        assert!(shortcut(
            "codex",
            "mainframe-fallow-quality",
            change("PostToolUse", code)
        ));
        let notes = "*** Begin Patch\n*** Update File: .docs/todo\n*** End Patch";
        assert!(!shortcut(
            "codex",
            "mainframe-todo-limits",
            change("PreToolUse", notes)
        ));
        let js = "*** Begin Patch\n*** Add File: src/Foo.TSX\n*** End Patch";
        assert!(!shortcut(
            "codex",
            "mainframe-fallow-quality",
            change("PreToolUse", js)
        ));
        let moved =
            "*** Begin Patch\n*** Update File: example.txt\n*** Move to: example.JS\n*** End Patch";
        assert!(!shortcut(
            "codex",
            "mainframe-fallow-quality",
            change("PostToolUse", moved)
        ));
    }

    #[test]
    fn zcode_edit_aliases_use_the_canonical_path_boundary() {
        let classify = |args, cwd| {
            shortcut(
                "zcode",
                "mainframe-todo-limits",
                json!({"hookEventName":"PreToolUse","toolName":"Edit","toolInput":args,"cwd":cwd}),
            )
        };
        assert!(classify(json!({"filePath":"src/main.rs"}), "/"));
        assert!(classify(json!({"path":"/src/main.rs"}), "/.docs"));
        assert!(!classify(json!({"file_path":"todo"}), "/.docs"));
        assert!(!classify(json!({"path":"/.docs/./todo"}), "/"));
        assert!(!classify(
            json!({"filePath":"a.rs","path":"/.docs/todo"}),
            "/"
        ));
        assert!(!shortcut(
            "zcode",
            "mainframe-pre-shell",
            json!({
                "hook_event_name": "SessionStart",
                "hookEventName": "PreToolUse",
                "toolName": "Bash",
                "toolInput": {"command": "git status"}
            }),
        ));
    }
}
