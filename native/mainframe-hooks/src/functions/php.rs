//! PHP and inline HTML share one parse. Only declared names identify callables.
use super::{Function, MAX_FUNCTIONS, MAX_NAME_BYTES};
use tree_sitter::Node;

pub(super) fn collect(root: Node<'_>, source: &[u8]) -> Option<Vec<Function>> {
    let mut scan = Scan {
        source,
        namespace: String::new(),
        rows: Vec::new(),
    };
    let mut bracketed = None;
    for node in root.named_children(&mut root.walk()) {
        if node.kind() != "namespace_definition" {
            scan.visit(node, None, 0)?;
            continue;
        }
        let body = node.child_by_field_name("body");
        if *bracketed.get_or_insert(body.is_some()) != body.is_some() {
            return None;
        }
        scan.namespace.clear();
        if let Some(path) = node.child_by_field_name("name") {
            for part in path
                .named_children(&mut path.walk())
                .filter(|n| !n.is_extra())
            {
                if part.kind() != "name" {
                    return None;
                }
                scan.namespace.push_str(part.utf8_text(source).ok()?);
                scan.namespace.push('\\');
            }
        }
        if let Some(block) = body {
            scan.visit(block, None, 0)?;
            scan.namespace.clear();
        }
    }
    Some(scan.rows)
}

struct Scan<'a> {
    source: &'a [u8],
    namespace: String,
    rows: Vec<Function>,
}

impl Scan<'_> {
    fn record(&mut self, node: Node<'_>, owner: Option<&str>) -> Option<()> {
        let Some(body) = node.child_by_field_name("body") else {
            return Some(()); // Interface or abstract signature.
        };
        let id = node
            .child_by_field_name("name")?
            .utf8_text(self.source)
            .ok()?;
        let name = match owner {
            Some(class) => format!("{}{class}::{id}", self.namespace),
            None => format!("{}{id}", self.namespace),
        };
        if self.rows.len() == MAX_FUNCTIONS || name.len() > MAX_NAME_BYTES {
            return None;
        }
        let start = node
            .children(&mut node.walk())
            .find(|n| !n.is_extra() && n.kind() != "attribute_list")?
            .start_position()
            .row;
        self.rows
            .push((name, start + 1, body.end_position().row - start + 1));
        Some(())
    }

    fn visit(&mut self, node: Node<'_>, mut owner: Option<&str>, depth: usize) -> Option<()> {
        if depth > 128 {
            return None;
        }
        match node.kind() {
            "class_declaration"
            | "trait_declaration"
            | "enum_declaration"
            | "interface_declaration" => {
                let name = node
                    .child_by_field_name("name")?
                    .utf8_text(self.source)
                    .ok()?;
                return self.visit(node.child_by_field_name("body")?, Some(name), depth + 1);
            }
            "anonymous_class" => owner = None,
            "method_declaration" if owner.is_some() => self.record(node, owner)?,
            // Even inside a method or closure, a named function belongs to its namespace.
            "function_definition" => self.record(node, None)?,
            "namespace_definition" => return None,
            "function_call_expression" => {
                let callee = node.child_by_field_name("function")?;
                if callee.kind() == "name"
                    && callee
                        .utf8_text(self.source)
                        .ok()?
                        .eq_ignore_ascii_case("__halt_compiler")
                {
                    return None; // Subsequent bytes can be arbitrary data.
                }
            }
            "php_tag"
                if node.byte_range().len() == 5
                    && !matches!(
                        self.source.get(node.end_byte()),
                        None | Some(b' ' | b'\t' | b'\n' | b'\r')
                    ) =>
            {
                return None
            }
            _ => {}
        }
        for child in node.named_children(&mut node.walk()) {
            self.visit(child, owner, depth + 1)?;
        }
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use crate::functions::parse;

    #[test]
    fn namespace_forms_and_named_bodies() {
        let src = r#"<?php
namespace App\Api;
trait Loader {
    #[Example]
    final public static
    function &fetch() {
        if (true) { function helper() {} }
    }
}
interface Api { public function get(); }
abstract class Store { abstract protected function get(); use Loader; }
enum State { case Done; public function label() {} }
namespace Other;
class Store { function get() {} }
function fetch() {}
"#;
        assert_eq!(
            parse("php", src.as_bytes()).unwrap(),
            [
                (r"App\Api\Loader::fetch".into(), 5, 4),
                (r"App\Api\helper".into(), 7, 1),
                (r"App\Api\State::label".into(), 12, 1),
                (r"Other\Store::get".into(), 14, 1),
                (r"Other\fetch".into(), 15, 1),
            ]
        );
        let grouped = br"<?php namespace One { function f() {} }
namespace Two { function f() {} }
namespace { function f() {} }";
        assert_eq!(
            parse("php", grouped).unwrap(),
            [
                (r"One\f".into(), 1, 1),
                (r"Two\f".into(), 2, 1),
                ("f".into(), 3, 1)
            ]
        );
    }

    #[test]
    fn mixed_html_uses_only_php_regions() {
        let src = r#"<script>function fake() {}</script>
<? if ($ready): ?>
<?php function render($item) { ?>
    <b><?= $item ?></b>
    <script>function fake() {}</script>
<?php } ?>
<? endif; ?>
<?php
$literal = <<<'TEXT'
function fake() { ?>
TEXT;
$callback = function () { return fn() => "function fake() {}"; };
$x = new class { public function hidden() { function visible() {} } };
"#;
        assert_eq!(
            parse("php", src.as_bytes()).unwrap(),
            [("render".into(), 3, 4), ("visible".into(), 13, 1)]
        );
        assert_eq!(parse("php", b"function fake() {}").unwrap(), []);
    }

    #[test]
    fn preserve_duplicates_and_skip_unreliable_snapshots() {
        assert_eq!(
            parse(
                "php",
                b"<?php if ($x) {function F(){}} else {function f(){}}"
            )
            .unwrap(),
            [("F".into(), 1, 1), ("f".into(), 1, 1)]
        );
        for text in [
            "<?php function valid() {} function incomplete() {",
            "<?php namespace A; function f() {} namespace B { function g() {} }",
            "<?php __HALT_COMPILER(); function fake() {}",
            "<?phpfunction fake(){}",
            "<?php\x0cfunction fake(){}",
        ] {
            assert!(parse("php", text.as_bytes()).is_none(), "{text}");
        }
        let many = format!("<?php {}", "function f() {}\n".repeat(1025));
        assert!(parse("php", many.as_bytes()).is_none());
    }
}
