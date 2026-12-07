//! Report live TCP listeners for recognized development servers in one Git worktree.
//! Return only fixed service labels and ports. No process or project state is changed.

use crate::listeners;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

fn worktree(directory: &Path) -> Option<PathBuf> {
    // Avoid Git entirely outside a checkout. Git resolves linked worktrees and
    // submodules and applies its ownership checks. Ignore inherited Git overrides.
    let checkout = directory
        .ancestors()
        .find(|p| p.join(".git").symlink_metadata().is_ok())?;
    let output = Command::new("/usr/bin/git")
        .args(["rev-parse", "--show-toplevel"])
        .current_dir(directory)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("GIT_CONFIG_NOSYSTEM", "1")
        .env("GIT_CONFIG_GLOBAL", "/dev/null")
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }
    let path = Path::new(std::str::from_utf8(output.stdout.strip_suffix(b"\n")?).ok()?);
    if !path.is_absolute() {
        return None;
    }
    let root = path.canonicalize().ok()?;
    (root == checkout).then_some(root)
}

fn list(root: &Path, observed: Vec<listeners::Listener>, budget: usize) -> Option<String> {
    let mut entries = Vec::new();
    for listener in observed {
        // A fixed vocabulary distinguishes common monorepo layouts without
        // injecting directory names, command arguments, or paths into model input.
        let role = listener
            .cwd
            .strip_prefix(root)
            .ok()?
            .ancestors()
            .find_map(|p| match p.file_name()?.to_str()? {
                "web" | "frontend" | "client" => Some("frontend "),
                "api" | "backend" | "server" => Some("backend "),
                _ => None,
            })
            .unwrap_or("");
        entries.push(format!("{role}{} TCP {}", listener.kind, listener.port));
    }
    entries.sort();
    entries.dedup();
    let mut result = String::new();
    for entry in entries {
        let separator = if result.is_empty() { "" } else { ", " };
        if result.len() + separator.len() + entry.len() <= budget {
            result.push_str(separator);
            result.push_str(&entry);
        }
    }
    (!result.is_empty()).then_some(result)
}

pub(crate) fn findings(directory: &Path, budget: usize) -> Option<String> {
    let root = worktree(directory)?;
    list(&root, listeners::observe(&root), budget)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_repo_configuration_cannot_expand_observation_into_its_parent() {
        let parent = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("mainframe-worktree-root-{}", std::process::id()));
        std::fs::create_dir(&parent).unwrap();
        let root = parent.join("repo");
        assert!(Command::new("/usr/bin/git")
            .args(["init", "-q", "--template="])
            .arg(&root)
            .status()
            .unwrap()
            .success());
        assert!(Command::new("/usr/bin/git")
            .current_dir(&root)
            .args(["config", "core.worktree"])
            .arg(&parent)
            .status()
            .unwrap()
            .success());
        let observed = worktree(&root);
        std::fs::remove_dir_all(&parent).unwrap();
        assert!(observed.is_none());
    }

    #[test]
    fn message_budget_retains_whole_stable_entries_and_no_private_directory_names() {
        let root = Path::new("/test");
        let observed = [60000, 60000, 61000, 62000]
            .into_iter()
            .map(|port| listeners::Listener {
                cwd: root.join("private name/api"),
                port,
                kind: "Go run",
            })
            .collect();
        let entry = "backend Go run TCP 60000";
        assert_eq!(list(root, observed, entry.len()).as_deref(), Some(entry));
    }
}
