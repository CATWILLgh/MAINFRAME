//! Named Java and Kotlin declarations. Never resolve imports or load project code.
mod signature;
#[cfg(test)]
mod tests;

use super::{Function, MAX_FUNCTIONS, MAX_NAME_BYTES};
use tree_sitter::Node;

pub(super) fn collect(root: Node<'_>, source: &[u8]) -> Option<Vec<Function>> {
    let mut scan = Scan {
        source,
        rows: Vec::new(),
        params: Vec::new(),
    };
    scan.walk(root, "", 0)?;
    Some(scan.rows)
}

struct Scan<'a> {
    source: &'a [u8],
    rows: Vec<Function>,
    params: Vec<&'a str>,
}

fn child<'a>(node: Node<'a>, kind: &str) -> Option<Node<'a>> {
    let mut cursor = node.walk();
    let found = node.children(&mut cursor).find(|n| n.kind() == kind);
    found
}

fn start_line(node: Node<'_>) -> Option<usize> {
    for part in node.children(&mut node.walk()).filter(|n| !n.is_extra()) {
        if part.kind() != "modifiers" {
            return Some(part.start_position().row);
        }
        for item in part.children(&mut part.walk()) {
            if !item.is_extra() && !matches!(item.kind(), "annotation" | "marker_annotation") {
                return Some(item.start_position().row);
            }
        }
    }
    None
}

impl Scan<'_> {
    // Use the tree cursor for expressions (including long concatenations).
    // Only named scopes consume recursion depth.
    fn walk(&mut self, root: Node<'_>, scope: &str, depth: usize) -> Option<()> {
        if depth > 64 {
            return None;
        }
        let mut cursor = root.walk();
        if !cursor.goto_first_child() {
            return Some(());
        }
        loop {
            let item = cursor.node();
            match item.kind() {
                "object_literal"
                | "object_creation_expression"
                | "annotation"
                | "marker_annotation"
                | "anonymous_initializer"
                | "getter"
                | "setter" => {}
                "class_declaration"
                | "record_declaration"
                | "enum_declaration"
                | "interface_declaration"
                | "annotation_type_declaration"
                | "object_declaration"
                | "companion_object"
                | "enum_constant"
                | "enum_entry"
                | "method_declaration"
                | "constructor_declaration"
                | "compact_constructor_declaration"
                | "function_declaration"
                | "secondary_constructor" => {
                    let before = self.params.len();
                    self.declaration(item, scope, depth)?;
                    self.params.truncate(before);
                }
                _ if item.is_named() && !item.is_extra() && cursor.goto_first_child() => continue,
                _ => {}
            }
            while !cursor.goto_next_sibling() {
                if !cursor.goto_parent() || cursor.depth() == 0 {
                    return Some(());
                }
            }
        }
    }

    fn declaration(&mut self, node: Node<'_>, scope: &str, depth: usize) -> Option<()> {
        let (body, callable) = match node.kind() {
            "function_declaration" => (child(node, "function_body"), true),
            // Kotlin inlines the constructor block into its declaration.
            "secondary_constructor" => (child(node, "{").map(|_| node), true),
            "constructor_declaration"
            | "compact_constructor_declaration"
            | "method_declaration" => (node.child_by_field_name("body"), true),
            _ => (Some(node), false),
        };
        let Some(body) = body else { return Some(()) };
        let base = match node.kind() {
            "constructor_declaration"
            | "compact_constructor_declaration"
            | "secondary_constructor" => "<init>",
            _ => {
                let id = node
                    .child_by_field_name("name")
                    .or_else(|| child(node, "type_identifier"))
                    .or_else(|| child(node, "simple_identifier"));
                match id {
                    Some(n) => {
                        // Free-form Kotlin test labels cannot safely become diagnostic identifiers.
                        let Some(value) = signature::identifier(n, self.source) else {
                            return Some(());
                        };
                        value
                    }
                    None if node.kind() == "companion_object" => "Companion",
                    _ => return None,
                }
            }
        };
        if let Some(list) = child(node, "type_parameters") {
            for p in list
                .named_children(&mut list.walk())
                .filter(|n| n.kind() == "type_parameter")
            {
                if self.params.len() >= MAX_NAME_BYTES {
                    return None;
                }
                self.params.push(signature::identifier(
                    child(p, "type_identifier")?,
                    self.source,
                )?);
            }
        }
        let mut name = if scope.is_empty() {
            String::new()
        } else {
            format!("{scope}.")
        };
        if callable {
            name.push_str(&signature::callable(node, base, self.source, &self.params)?);
        } else {
            name.push_str(base);
        }
        if name.len() > MAX_NAME_BYTES {
            return None;
        }
        if callable {
            if self.rows.len() == MAX_FUNCTIONS {
                return None;
            }
            let start = start_line(node)?;
            self.rows
                .push((name.clone(), start + 1, body.end_position().row - start + 1));
        }
        self.walk(body, &name, depth + 1)
    }
}
