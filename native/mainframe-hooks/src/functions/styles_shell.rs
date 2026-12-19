use super::{Function, MAX_FUNCTIONS, MAX_NAME_BYTES};
use tree_sitter::Node;

pub(super) fn css(root: Node<'_>, source: &[u8]) -> Option<Vec<Function>> {
    let mut rows = Vec::new();
    rules(root, source, 0xcbf29ce484222325, 0, &mut rows)?;
    Some(rows)
}

fn rules(
    parent: Node<'_>,
    source: &[u8],
    scope: u64,
    depth: usize,
    rows: &mut Vec<Function>,
) -> Option<()> {
    if depth > 128 {
        return None;
    }
    for node in parent.named_children(&mut parent.walk()) {
        // The grammar also accepts declaration snippets at file scope.
        if depth == 0 && node.kind() == "declaration" {
            return None;
        }
        let Some(block) = node
            .named_children(&mut node.walk())
            .find(|n| n.kind() == "block")
        else {
            continue;
        };
        // Fold each ancestor prelude once with FNV-1a. NUL separates levels
        // (the input contract forbids it). Never emit selector text.
        let header = &source[node.start_byte()..block.start_byte()];
        let key = header
            .trim_ascii_end()
            .iter()
            .chain([&0])
            .fold(scope, |hash, byte| {
                (hash ^ u64::from(*byte)).wrapping_mul(0x100000001b3)
            });
        if node.kind() == "rule_set" {
            record(rows, format!("{key:016x}"), node, block)?;
        }
        rules(block, source, key, depth + 1, rows)?;
    }
    Some(())
}

pub(super) fn bash(root: Node<'_>, source: &[u8]) -> Option<Vec<Function>> {
    if let Some(script) = source.strip_prefix(b"#!") {
        let line = std::str::from_utf8(script.split(|b| *b == b'\n').next()?).ok()?;
        let mut words = line.split_ascii_whitespace();
        let mut command = words.next()?;
        if command.rsplit('/').next()? == "env" {
            command = words.next()?;
            if command == "-S" {
                command = words.next()?;
            }
        }
        if command.contains('=')
            || command.starts_with('-')
            || !matches!(command.rsplit('/').next()?, "bash" | "sh")
        {
            return None;
        }
    }
    let mut rows = Vec::new();
    shell_functions(root, source, 0, &mut rows)?;
    Some(rows)
}

fn shell_functions(
    node: Node<'_>,
    source: &[u8],
    depth: usize,
    rows: &mut Vec<Function>,
) -> Option<()> {
    if depth > 128 {
        return None;
    }
    match node.kind() {
        "heredoc_body" => return Some(()),
        "function_definition" => {
            let name = node.child_by_field_name("name")?.utf8_text(source).ok()?;
            if name.len() > MAX_NAME_BYTES {
                return None;
            }
            if name.starts_with(|c: char| c.is_ascii_alphabetic() || c == '_')
                && name
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
            {
                record(
                    rows,
                    name.to_owned(),
                    node,
                    node.child_by_field_name("body")?,
                )?;
            }
        }
        // Bash requires a command in a brace group. The grammar allows none.
        "compound_statement" if node.named_children(&mut node.walk()).all(|n| n.is_extra()) => {
            return None;
        }
        _ => {}
    }
    for child in node.named_children(&mut node.walk()) {
        shell_functions(child, source, depth + 1, rows)?;
    }
    Some(())
}

fn record(rows: &mut Vec<Function>, key: String, node: Node<'_>, body: Node<'_>) -> Option<()> {
    if rows.len() == MAX_FUNCTIONS {
        return None;
    }
    let first = node.start_position().row;
    rows.push((key, first + 1, body.end_position().row - first + 1));
    Some(())
}

#[cfg(test)]
mod tests {
    use super::super::{parse, MAX_FUNCTIONS, MAX_NAME_BYTES};

    #[test]
    fn css_only_style_rules_with_opaque_identity() {
        let src = r#"/* fake {} */
@keyframes pulse { from { opacity: 0; } to { opacity: 1; } }
@font-face { font-family: demo; }
@media screen {
    .card,
    [data-label="private"] {
        content: "}";
    }
}
"#;
        let rows = parse("css", src.as_bytes()).unwrap();
        assert_eq!(rows.len(), 1);
        let (key, line, lines) = &rows[0];
        assert_eq!((*line, *lines), (5, 4));
        assert_eq!(key.len(), 16);
        assert!(key.bytes().all(|b| b.is_ascii_hexdigit()));
        let changed = format!("\n{}", src.replace("content", "color"));
        assert_eq!(&parse("css", changed.as_bytes()).unwrap()[0].0, key);
    }

    #[test]
    fn css_distinguishes_ancestors_but_preserves_duplicate_keys() {
        let src = b".x {} .x{} @media print { .x {} } @media screen { .x {} }
                    @layer base { .x {} } @layer other { .x {} }
                    .a { & .x {} } .b { & .x {} }";
        let rows = parse("css", src).unwrap();
        assert_eq!(rows.len(), 10);
        assert_eq!(rows[0].0, rows[1].0);
        let keys: std::collections::HashSet<_> = rows.iter().map(|r| &r.0).collect();
        assert_eq!(keys.len(), 9);
    }

    #[test]
    fn bash_spans_ignore_heredocs_strings_and_comments() {
        let src = br#"#!/usr/bin/env -S bash -eu
# fake() { :; }
run_task() {
    echo 'quoted() { :; }'
    cat <<'END'
fake() { :; }
END
}
function helper (
    :
)
helper() { :; }
"#;
        assert_eq!(
            parse("bash", src).unwrap(),
            [
                ("run_task".into(), 3, 6),
                ("helper".into(), 9, 3),
                ("helper".into(), 12, 1),
            ]
        );
        assert_eq!(parse("bash", b"#!/bin/sh\nf() { :; }").unwrap().len(), 1);
    }

    #[test]
    fn bash_collects_simple_names_in_command_blocks_only() {
        let src = br#"#!/usr/bin/env bash
outer() { task-name() { :; }; }
odd.name() { :; }
cat <<END
$(fake() { :; })
END
"#;
        assert_eq!(
            parse("bash", src).unwrap(),
            [("outer".into(), 2, 1), ("task-name".into(), 2, 1)]
        );
    }

    #[test]
    fn skip_unsupported_interpreters_and_incomplete_snapshots() {
        for shebang in [
            "#!/bin/zsh",
            "#! /usr/bin/env fish",
            "#!/usr/bin/env -S python bash",
            "#!/usr/bin/env -S SHELL=/bin/bash zsh",
        ] {
            let src = format!("{shebang}\nf() {{ :; }}");
            assert!(parse("bash", src.as_bytes()).is_none());
        }
        assert!(parse("bash", b"ok() { :; }\nbroken() {").is_none());
        assert!(parse("bash", b"ok() { :; }\nbroken() { # empty\n}").is_none());
        assert!(parse("bash", b"ok() { :; }\ncat <<END\nfake() { :; }\n").is_none());
        assert!(parse("css", b".ok {} .broken {").is_none());
        assert!(parse("css", b".ok {} color: red;").is_none());
    }

    #[test]
    fn reject_excessive_counts_names_and_nesting() {
        for (lang, item) in [("css", ".x {}\n"), ("bash", "f() { :; }\n")] {
            assert_eq!(parse(lang, b"").unwrap(), []);
            assert!(parse(lang, item.repeat(MAX_FUNCTIONS + 1).as_bytes()).is_none());
        }
        let src = format!("{}() {{ :; }}", "x".repeat(MAX_NAME_BYTES + 1));
        assert!(parse("bash", src.as_bytes()).is_none());
        let deep = format!("{}{}", ".x {".repeat(150), "}".repeat(150));
        assert!(parse("css", deep.as_bytes()).is_none());
        let deep = format!("{}:; {}", "f() { ".repeat(150), "}; ".repeat(150));
        assert!(parse("bash", deep.as_bytes()).is_none());
    }
}
