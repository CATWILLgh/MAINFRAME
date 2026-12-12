//! JS, JSX, TypeScript and TSX share binding rules, but not a grammar.
//! Follow lexical owners only. Never assign arbitrary callbacks to their caller.
use super::{Function, MAX_FUNCTIONS, MAX_NAME_BYTES};
use tree_sitter::Node;

pub(super) fn collect(root: Node<'_>, source: &[u8]) -> Option<Vec<Function>> {
    let mut scan = Scan {
        source,
        rows: Vec::new(),
    };
    scan.visit(root, "", 0)?;
    Some(scan.rows)
}

struct Scan<'a> {
    source: &'a [u8],
    rows: Vec<Function>,
}

fn first(node: Node<'_>) -> Option<Node<'_>> {
    let mut cursor = node.walk();
    let child = node.named_children(&mut cursor).find(|n| !n.is_extra());
    child
}

// A wrapper's optional comparator/dependencies do not implement the binding.
fn wrapped<'a>(node: Node<'a>, source: &[u8]) -> Option<Node<'a>> {
    let callee = node
        .child_by_field_name("function")?
        .utf8_text(source)
        .ok()?;
    match callee.strip_prefix("React.").unwrap_or(callee) {
        "memo" | "forwardRef" | "useCallback" => first(node.child_by_field_name("arguments")?),
        _ => None,
    }
}

pub(super) fn binding(node: Node<'_>, source: &[u8]) -> Option<String> {
    let field = match node.kind() {
        "pair" => "key",
        "field_definition" => "property",
        _ => "name",
    };
    let id = node.child_by_field_name(field)?;
    if !matches!(
        id.kind(),
        "identifier" | "type_identifier" | "property_identifier" | "private_property_identifier"
    ) {
        return None;
    }
    let text = id.utf8_text(source).ok()?;
    (!text.contains('\\')).then(|| text.to_owned())
}

pub(super) fn unwrap_value<'a>(mut node: Node<'a>, source: &[u8]) -> Option<Node<'a>> {
    // Unwrap expressions iteratively, without descending into arbitrary calls.
    loop {
        let inner = match node.kind() {
            "parenthesized_expression"
            | "as_expression"
            | "satisfies_expression"
            | "non_null_expression" => first(node),
            "call_expression" => wrapped(node, source),
            _ => break,
        };
        node = inner?;
    }
    Some(node)
}

fn qualified(scope: &str, name: &str) -> String {
    if scope.is_empty() {
        name.to_owned()
    } else {
        format!("{scope}.{name}")
    }
}

impl Scan<'_> {
    fn visit(&mut self, node: Node<'_>, scope: &str, depth: usize) -> Option<()> {
        if depth > 64 || scope.len() > MAX_NAME_BYTES {
            return None;
        }
        let next = depth + 1;
        match node.kind() {
            "program"
            | "statement_block"
            | "if_statement"
            | "else_clause"
            | "try_statement"
            | "catch_clause"
            | "finally_clause"
            | "switch_statement"
            | "switch_body"
            | "switch_case"
            | "switch_default"
            | "for_statement"
            | "for_in_statement"
            | "while_statement"
            | "do_statement"
            | "labeled_statement"
            | "class_body"
            | "object"
            | "lexical_declaration"
            | "variable_declaration" => {
                let mut cursor = node.walk();
                for child in node.named_children(&mut cursor) {
                    self.visit(child, scope, next)?;
                }
            }
            "export_statement" => {
                if let Some(decl) = node.child_by_field_name("declaration") {
                    self.visit(decl, scope, next)?;
                } else if let Some(value) = node.child_by_field_name("value") {
                    self.value(value, "default", next)?;
                }
            }
            "variable_declarator" | "pair" | "public_field_definition" | "field_definition" => {
                if let (Some(name), Some(value)) = (
                    binding(node, self.source),
                    node.child_by_field_name("value"),
                ) {
                    self.value(value, &qualified(scope, &name), next)?;
                }
            }
            "class_declaration"
            | "abstract_class_declaration"
            | "function_declaration"
            | "generator_function_declaration"
            | "method_definition" => {
                if let Some(name) = binding(node, self.source) {
                    self.value(node, &qualified(scope, &name), next)?;
                }
            }
            _ => {}
        }
        Some(())
    }

    fn value(&mut self, node: Node<'_>, name: &str, depth: usize) -> Option<()> {
        let Some(node) = unwrap_value(node, self.source) else {
            return Some(());
        };
        match node.kind() {
            "object" => self.visit(node, name, depth),
            "class" | "class_declaration" | "abstract_class_declaration" => {
                self.visit(node.child_by_field_name("body")?, name, depth)
            }
            "function_declaration"
            | "generator_function_declaration"
            | "method_definition"
            | "function_expression"
            | "generator_function"
            | "arrow_function" => {
                let body = node.child_by_field_name("body")?;
                if self.rows.len() == MAX_FUNCTIONS || name.len() > MAX_NAME_BYTES {
                    return None;
                }
                let start = node.start_position().row;
                self.rows.push((
                    name.to_owned(),
                    start + 1,
                    body.end_position().row - start + 1,
                ));
                if body.kind() == "statement_block" {
                    self.visit(body, name, depth)?;
                }
                Some(())
            }
            _ => Some(()),
        }
    }
}

#[cfg(test)]
mod tests {
    use crate::functions::parse;

    #[test]
    fn tsx_wrapper_keeps_only_the_component_binding() {
        let source = r#"export const Panel = React.memo(forwardRef<HTMLDivElement, Props>(
  (props, ref) => (
    <div ref={ref}>{props.items.map(item => <i>{item}</i>)}</div>
  )
), (a, b) => a.id === b.id);
export default () => <Panel/>;
"#;
        assert_eq!(
            parse("tsx", source.as_bytes()).unwrap(),
            [("Panel".into(), 2, 3), ("default".into(), 6, 1)]
        );
    }

    #[test]
    fn distinct_owners_and_callbacks() {
        let source = r#"class A {
  render() {
    const click = useCallback(() => {
      alert("}");
    }, []);
    return <p onClick={click} />;
  }
}
class B { render = () => null }
const api = {load: async () => {}, nested: { save() {} }};
const other = factory(() => null);
items.map(function unrelated() {});
"#;
        for language in ["js", "tsx"] {
            assert_eq!(
                parse(language, source.as_bytes()).unwrap(),
                [
                    ("A.render".into(), 2, 6),
                    ("A.render.click".into(), 3, 3),
                    ("B.render".into(), 9, 1),
                    ("api.load".into(), 10, 1),
                    ("api.nested.save".into(), 10, 1)
                ]
            );
        }
    }

    #[test]
    fn dialect_and_overload_boundaries() {
        let source = r#"function read(input: string): string;
function read(input: unknown) {
    return <string>input;
}
const load = ((x: string) => x) satisfies Reader;
"#;
        assert_eq!(
            parse("ts", source.as_bytes()).unwrap(),
            [("read".into(), 2, 3), ("load".into(), 5, 1)]
        );
        assert!(parse("tsx", source.as_bytes()).is_none());
        assert!(parse("js", source.as_bytes()).is_none());
        assert!(parse("tsx", b"const Ok = () => 1; const Partial = () => <A>").is_none());
    }

    #[test]
    fn conditional_and_exception_scopes_preserve_ambiguity() {
        let source = b"function run() {
if (ok) { const call = () => 1 }
else { function call() {} }
try { const save = () => 1 } catch { function log() {} }
}";
        assert_eq!(
            parse("js", source).unwrap(),
            [
                ("run".into(), 1, 5),
                ("run.call".into(), 2, 1),
                ("run.call".into(), 3, 1),
                ("run.save".into(), 4, 1),
                ("run.log".into(), 4, 1)
            ]
        );
    }

    #[test]
    fn ambiguity_is_preserved_and_excess_depth_skips_the_snapshot() {
        let source = b"function same() {}\nfunction same() {}\nconst { x } = y;";
        assert_eq!(
            parse("js", source).unwrap(),
            [("same".into(), 1, 1), ("same".into(), 2, 1)]
        );
        let deep = format!("{}{}", "function f(){".repeat(80), "}".repeat(80));
        assert!(parse("js", deep.as_bytes()).is_none());
    }
}
