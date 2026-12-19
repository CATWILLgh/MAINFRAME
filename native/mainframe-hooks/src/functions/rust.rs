//! Measure source items only. Token trees are opaque and no macros run.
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

// Keep concrete type specializations distinct, but never embed comments,
// const values or macro inputs in diagnostics. Duplicate keys stay ambiguous.
fn impl_name(node: Node<'_>, source: &[u8]) -> Option<String> {
    let mut params = std::collections::HashSet::new();
    if let Some(list) = node.child_by_field_name("type_parameters") {
        for p in list.named_children(&mut list.walk()) {
            if let Some(name) = p.child_by_field_name("name") {
                params.insert(name.utf8_text(source).ok()?);
            }
        }
    }
    let render = |n| type_name(n, source, &params);
    let ty = render(node.child_by_field_name("type")?)?;
    match node.child_by_field_name("trait") {
        Some(tr) => Some(format!("<{ty} as {}>", render(tr)?)),
        None => Some(ty),
    }
}

fn type_name(
    node: Node<'_>,
    source: &[u8],
    params: &std::collections::HashSet<&str>,
) -> Option<String> {
    let mut out = String::new();
    let mut cursor = node.walk();
    loop {
        let n = cursor.node();
        if !n.is_extra() {
            let token = match n.kind() {
                "lifetime" => "'_",
                "block" | "macro_invocation" | "negative_literal" => "_",
                k if k.ends_with("_literal") || cursor.field_name() == Some("length") => "_",
                _ if cursor.goto_first_child() => continue,
                "identifier" | "type_identifier" | "primitive_type" => {
                    let text = n.utf8_text(source).ok()?;
                    if params.contains(text) {
                        "_"
                    } else {
                        text
                    }
                }
                "<" | ">" | "::" | "," | "&" | "mutable_specifier" | "const" | "*" | "self"
                | "Self" | "super" | "crate" | "(" | ")" | "[" | "]" | ";" | "_" | "dyn" | "as"
                | "+" | "=" | "!" | "fn" | "->" | "unsafe" => n.utf8_text(source).ok()?,
                _ => return None,
            };
            if token == ">" && out.ends_with(',') {
                out.pop();
            }
            let word = |c: char| c.is_alphanumeric() || c == '_';
            if out.ends_with(word) && token.starts_with(word) {
                out.push(' ');
            }
            out.push_str(token);
            if out.len() > MAX_NAME_BYTES {
                return None;
            }
        }
        while !cursor.goto_next_sibling() {
            if !cursor.goto_parent() {
                return (!out.is_empty()).then_some(out);
            }
        }
    }
}

impl Scan<'_> {
    fn owner(&self, node: Node<'_>) -> Option<String> {
        if node.kind() == "impl_item" {
            return impl_name(node, self.source);
        }
        let name = node.child_by_field_name("name")?;
        if !matches!(name.kind(), "identifier" | "type_identifier") {
            return None;
        }
        Some(name.utf8_text(self.source).ok()?.to_owned())
    }

    fn visit(&mut self, node: Node<'_>, scope: &str, depth: usize) -> Option<()> {
        if depth > 128 {
            return None;
        }
        match node.kind() {
            "macro_definition"
            | "macro_invocation"
            | "token_tree"
            | "attribute_item"
            | "inner_attribute_item"
            | "function_signature_item"
            | "foreign_mod_item" => return Some(()),
            "function_item" | "mod_item" | "trait_item" | "impl_item" | "const_item"
            | "static_item" => {
                let Some(body) = node
                    .child_by_field_name("body")
                    .or_else(|| node.child_by_field_name("value"))
                else {
                    return Some(());
                };
                let mut name = self.owner(node)?;
                if !scope.is_empty() {
                    name = format!("{scope}::{name}");
                }
                if name.len() > MAX_NAME_BYTES {
                    return None;
                }
                if node.kind() == "function_item" {
                    if self.rows.len() == MAX_FUNCTIONS {
                        return None;
                    }
                    let start = node.start_position().row;
                    self.rows
                        .push((name.clone(), start + 1, body.end_position().row - start + 1));
                }
                return self.visit(body, &name, depth + 1);
            }
            _ => {}
        }
        let mut cursor = node.walk();
        for child in node.named_children(&mut cursor) {
            // The grammar accepts snippets, even outside a block.
            if matches!(node.kind(), "source_file" | "declaration_list") {
                match child.kind() {
                    "let_declaration" => return None,
                    "expression_statement"
                        if super::only_child(child)?.kind() != "macro_invocation" =>
                    {
                        return None
                    }
                    _ => {}
                }
            }
            self.visit(child, scope, depth + 1)?;
        }
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use crate::functions::parse;

    #[test]
    fn lexical_owners_and_physical_lines() {
        let src = r#"mod api {
    trait Cache {
        fn required();
        #[inline]
        async fn load(&self) {}
    }
    impl<T> Store<T> {
        pub(crate)
        async fn load(&self) {
            if true { fn helper() {} }
            // }
            let _ = || "}";
        }
    }
    impl Cache for Store<String> { fn load(&self) {} }
    impl Cache for Store<u8> { fn load(&self) {} }
    impl<'a, T> crate::Cache<T> for &'a mut Store<T> { fn load(&self) {} }
}
extern "C" { fn external(); }
pub unsafe extern "C" fn r#type() {}
"#;
        assert_eq!(
            parse("rust", src.as_bytes()).unwrap(),
            [
                ("api::Cache::load".into(), 5, 1),
                ("api::Store<_>::load".into(), 8, 6),
                ("api::Store<_>::load::helper".into(), 10, 1),
                ("api::<Store<String> as Cache>::load".into(), 15, 1),
                ("api::<Store<u8> as Cache>::load".into(), 16, 1),
                (
                    "api::<&'_ mut Store<_> as crate::Cache<_>>::load".into(),
                    17,
                    1
                ),
                ("r#type".into(), 20, 1),
            ]
        );
    }

    #[test]
    fn equivalent_owners_do_not_restart_growth_or_expose_arguments() {
        for src in [
            "impl<T> Store< T, > { fn f() {} }",
            "impl<U> Store</* note */ U> { fn f() {} }",
            "impl Store<{987654321}> { fn f() {} }",
            "impl Store<987654321> { fn f() {} }",
            "impl Store<token!(private)> { fn f() {} }",
        ] {
            assert_eq!(
                parse("rust", src.as_bytes()).unwrap(),
                [("Store<_>::f".into(), 1, 1)],
                "{src}"
            );
        }
    }

    #[test]
    fn token_trees_are_opaque_and_duplicate_names_survive() {
        let src = r##"macro_rules! gen_f { () => { fn fake() {} }; }
emit! { fn more() {} }
invoke!(fn hidden() {});
#[cfg(unix)] fn run() { let _ = r#"fn fake() {}"#; }
#[cfg(windows)] fn run() { gen_f!(); }
"##;
        assert_eq!(
            parse("rust", src.as_bytes()).unwrap(),
            [("run".into(), 4, 1), ("run".into(), 5, 1)]
        );
    }

    #[test]
    fn reject_partial_files_and_excess_depth() {
        assert_eq!(parse("rust", b"").unwrap(), []);
        for src in [
            "fn ok() {} fn bad() {",
            "let x = 1; fn f() {}",
            "{fn f(){}}",
        ] {
            assert!(parse("rust", src.as_bytes()).is_none(), "{src}");
        }
        let deep = format!(
            "fn outer() {{}} fn f() {{{}{}}}",
            "{".repeat(150),
            "}".repeat(150)
        );
        assert!(parse("rust", deep.as_bytes()).is_none());
    }
}
