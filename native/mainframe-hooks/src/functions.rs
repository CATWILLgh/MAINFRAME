//! One bounded source snapshot per invocation. Never open project files.
mod javascript;
mod jvm;
mod php;
mod rust;
mod structure;
mod styles_shell;

use std::io::{self, Read, Write};
use std::process::ExitCode;
use tree_sitter::{Node, Parser};

const MAX_SOURCE: usize = 256 * 1024;
const MAX_OUTPUT: usize = 64 * 1024;
const MAX_FUNCTIONS: usize = 1024;
const MAX_NAME_BYTES: usize = 256;
type Function = (String, usize, usize);

fn only_child(node: Node<'_>) -> Option<Node<'_>> {
    let mut cursor = node.walk();
    let mut children = node.named_children(&mut cursor).filter(|n| !n.is_extra());
    let child = children.next()?;
    children.next().is_none().then_some(child)
}

// A method belongs to the receiver base type, independent of the local
// parameter name, pointer spelling, comments and generic type parameters.
fn receiver(method: Node<'_>) -> Option<Node<'_>> {
    let parameter = only_child(method.child_by_field_name("receiver")?)?;
    let mut ty = parameter.child_by_field_name("type")?;
    loop {
        ty = match ty.kind() {
            "pointer_type" | "parenthesized_type" => only_child(ty)?,
            "generic_type" => ty.child_by_field_name("type")?,
            "type_identifier" => return Some(ty),
            _ => return None,
        };
    }
}

// Keep each grammar reference in its own group so the linker can drop
// the others from a standalone executable, including in debug builds.
type Parse<T> = fn(&str, &[u8]) -> Option<Vec<T>>;

fn tree(grammar: tree_sitter::Language, source: &[u8]) -> Option<tree_sitter::Tree> {
    let mut parser = Parser::new();
    parser.set_language(&grammar).ok()?;
    let tree = parser.parse(source, None)?;
    (!tree.root_node().has_error()).then_some(tree)
}

fn parse_systems(language: &str, source: &[u8]) -> Option<Vec<Function>> {
    let grammar = match language {
        "bash" => tree_sitter_bash::LANGUAGE,
        "go" => tree_sitter_go::LANGUAGE,
        "java" => tree_sitter_java::LANGUAGE,
        "php" => tree_sitter_php::LANGUAGE_PHP,
        "rust" => tree_sitter_rust::LANGUAGE,
        _ => return None,
    };
    let tree = tree(grammar.into(), source)?;
    let root = tree.root_node();
    match language {
        "bash" => styles_shell::bash(root, source),
        "go" => go(root, source),
        "java" => jvm::collect(root, source),
        "php" => php::collect(root, source),
        "rust" => rust::collect(root, source),
        _ => None,
    }
}

fn parse_kotlin(language: &str, source: &[u8]) -> Option<Vec<Function>> {
    if language != "kotlin" {
        return None;
    }
    let tree = tree(tree_sitter_kt::LANGUAGE.into(), source)?;
    jvm::collect(tree.root_node(), source)
}

fn web_tree(language: &str, source: &[u8]) -> Option<tree_sitter::Tree> {
    let grammar = match language {
        "css" => tree_sitter_css::LANGUAGE,
        "js" => tree_sitter_javascript::LANGUAGE,
        "ts" => tree_sitter_typescript::LANGUAGE_TYPESCRIPT,
        "tsx" => tree_sitter_typescript::LANGUAGE_TSX,
        _ => return None,
    };
    tree(grammar.into(), source)
}

fn parse_web(language: &str, source: &[u8]) -> Option<Vec<Function>> {
    let tree = web_tree(language, source)?;
    if language == "css" {
        return styles_shell::css(tree.root_node(), source);
    }
    javascript::collect(tree.root_node(), source)
}

fn parse(language: &str, source: &[u8]) -> Option<Vec<Function>> {
    match language {
        "kotlin" => parse_kotlin(language, source),
        "css" | "js" | "ts" | "tsx" => parse_web(language, source),
        _ => parse_systems(language, source),
    }
}

fn inspect_go(language: &str, source: &[u8]) -> Option<Vec<structure::Hint>> {
    if language != "go" {
        return None;
    }
    let tree = tree(tree_sitter_go::LANGUAGE.into(), source)?;
    go(tree.root_node(), source)?;
    structure::analyze(tree.root_node(), source)
}

fn inspect_web(language: &str, source: &[u8]) -> Option<Vec<structure::Hint>> {
    if !matches!(language, "js" | "ts" | "tsx") {
        return None;
    }
    let tree = web_tree(language, source)?;
    structure::analyze(tree.root_node(), source)
}

pub fn systems() -> io::Result<ExitCode> {
    standalone(parse_systems, inspect_go)
}

pub fn web() -> io::Result<ExitCode> {
    standalone(parse_web, inspect_web)
}

pub fn kotlin() -> io::Result<ExitCode> {
    standalone(parse_kotlin, |_, _| None)
}

fn standalone(parser: Parse<Function>, inspect: Parse<structure::Hint>) -> io::Result<ExitCode> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    match args.as_slice() {
        [mode, language] if mode == "functions-v1" => {
            execute(language.to_str().unwrap_or_default(), parser)
        }
        [mode, language] if mode == "structure-v1" => {
            execute(language.to_str().unwrap_or_default(), inspect)
        }
        _ => Ok(ExitCode::FAILURE),
    }
}

fn go(root: Node<'_>, source: &[u8]) -> Option<Vec<Function>> {
    // The grammar also accepts documentation snippets with top-level statements.
    // Require file structure except for the empty snapshot of a new path.
    if source.is_empty() {
        return Some(Vec::new());
    }
    let mut functions = Vec::new();
    let mut cursor = root.walk();
    let mut declarations = root.named_children(&mut cursor).filter(|n| !n.is_extra());
    if declarations.next()?.kind() != "package_clause" {
        return None;
    }
    let mut imports_allowed = true;
    for node in declarations {
        match node.kind() {
            "import_declaration" if imports_allowed => continue,
            "const_declaration" | "type_declaration" | "var_declaration" => {
                imports_allowed = false;
                continue;
            }
            "function_declaration" | "method_declaration" => imports_allowed = false,
            _ => return None,
        }
        let name = node.child_by_field_name("name")?.utf8_text(source).ok()?;
        if name == "_" {
            continue;
        }
        let Some(body) = node.child_by_field_name("body") else {
            continue;
        };
        let qualified = if node.kind() == "method_declaration" {
            let owner = receiver(node)?.utf8_text(source).ok()?;
            format!("{owner}.{name}")
        } else {
            name.to_owned()
        };
        let first = node.start_position().row;
        let lines = body.end_position().row - first + 1;
        if functions.len() == MAX_FUNCTIONS || qualified.len() > MAX_NAME_BYTES {
            return None;
        }
        functions.push((qualified, first + 1, lines));
    }
    Some(functions)
}

pub fn run(language: &str, structure: bool) -> io::Result<ExitCode> {
    match (structure, language) {
        (false, _) => execute(language, parse),
        (true, "go") => execute(language, inspect_go),
        (true, _) => execute(language, inspect_web),
    }
}

fn execute<T: serde::Serialize>(language: &str, parse: Parse<T>) -> io::Result<ExitCode> {
    let mut input = Vec::new();
    io::stdin()
        .lock()
        .take(MAX_SOURCE as u64 + 1)
        .read_to_end(&mut input)?;
    if input.len() > MAX_SOURCE || std::str::from_utf8(&input).is_err() || input.contains(&0) {
        return Ok(ExitCode::from(2));
    }
    let Some(functions) = parse(language, &input) else {
        return Ok(ExitCode::from(2));
    };
    let output = serde_json::to_vec(&functions)?;
    if output.len() > MAX_OUTPUT {
        return Ok(ExitCode::from(2));
    }
    io::stdout().lock().write_all(&output)?;
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn named_bodies_only_with_inclusive_spans() {
        let source = r#"package p
// func Fake() {
func Load[T any](v T) {
    _ = func() { println("}") }
    _ = `func fake() {
}`
}
func (s /* receiver */ *Store[T]) Sync() {}
func (Other) Sync() {}
func (Store[Q]) Run() {}
func External()
func _() {}
"#;
        assert_eq!(
            parse("go", source.as_bytes()).unwrap(),
            [
                ("Load".to_string(), 3, 5),
                ("Store.Sync".to_string(), 8, 1),
                ("Other.Sync".to_string(), 9, 1),
                ("Store.Run".to_string(), 10, 1),
            ]
        );
    }

    #[test]
    fn reject_snippets_and_misplaced_declarations() {
        for text in [
            "func F() {}",
            "package p\npackage q\nfunc F() {}",
            "package p\nfunc F() {}\nprintln(1)\n",
            "package p\nfunc F() {}\nimport \"x\"",
        ] {
            assert!(parse("go", text.as_bytes()).is_none(), "{text}");
        }
    }

    #[test]
    fn never_use_partial_results() {
        assert_eq!(parse("go", b"").unwrap(), []);
        assert!(parse("go", b"package p\nfunc Valid() {}\nfunc Incomplete() {").is_none());
        let many = format!("package p\n{}", "func init() {}\n".repeat(1025));
        assert!(parse("go", many.as_bytes()).is_none());
    }
}
