//! Weakly connected components of direct references. Do not infer independence
//! via types, computed dispatch, shared state or code outside these bodies.
use super::{Definition, Hint, MAX_DEPTH};
use std::collections::{HashMap, HashSet};
use tree_sitter::Node;

#[derive(Default)]
struct Names<'a> {
    ids: HashMap<(&'a str, &'a str), usize>,
    methods: HashSet<&'a str>,
}

// An ambiguous binding anywhere in the function is enough to withhold
// grouping. Resolving lexical scopes would require language-specific analysis.
fn binds(kind: &str, field: Option<&str>) -> bool {
    match field {
        Some("parameter" | "parameters" | "alias") => true,
        Some("left") => matches!(
            kind,
            "short_var_declaration" | "range_clause" | "receive_statement" | "for_in_statement"
        ),
        Some("name") => matches!(
            kind,
            "function_declaration"
                | "function_expression"
                | "generator_function_declaration"
                | "generator_function"
                | "class_declaration"
                | "variable_declarator"
                | "var_spec"
                | "const_spec"
        ),
        _ => matches!(
            kind,
            "parameter_list" | "formal_parameters" | "type_parameter_list"
        ),
    }
}

impl Names<'_> {
    fn references(
        &self,
        def: &Definition<'_>,
        source: &[u8],
        record: &mut impl FnMut(usize),
        node: Node<'_>,
        binding: bool,
        depth: usize,
    ) -> Option<()> {
        if depth > MAX_DEPTH {
            return None;
        }
        match node.kind() {
            "identifier"
            | "shorthand_property_identifier"
            | "shorthand_property_identifier_pattern" => {
                let name = node.utf8_text(source).ok()?;
                if name.contains('\\') || (binding && Some(name) == def.receiver) {
                    return None;
                }
                if let Some(&id) = self.ids.get(&("", name)) {
                    if binding || Some(name) == def.receiver {
                        return None;
                    }
                    record(id);
                }
            }
            "selector_expression" | "member_expression" => {
                let (object, property) = if node.kind() == "selector_expression" {
                    ("operand", "field")
                } else {
                    ("object", "property")
                };
                let method = node.child_by_field_name(property)?.utf8_text(source).ok()?;
                if self.methods.contains(method) {
                    let receiver = node.child_by_field_name(object)?;
                    if !matches!(receiver.kind(), "identifier" | "this")
                        || receiver.utf8_text(source).ok() != def.receiver
                    {
                        return None;
                    }
                    record(*self.ids.get(&(def.owner, method))?);
                }
            }
            "with_statement" => return None,
            "call_expression"
                if node.child_by_field_name("function")?.kind() == "subscript_expression" =>
            {
                return None
            }
            "subscript_expression" if node.child_by_field_name("object")?.kind() == "this" => {
                return None
            }
            "function_declaration"
            | "function_expression"
            | "method_definition"
            | "generator_function_declaration"
            | "generator_function"
                if depth > 0 && def.receiver == Some("this") =>
            {
                return None
            }
            _ => {}
        }

        if node.named_child_count() == 0 {
            return Some(());
        }
        let mut cursor = node.walk();
        if cursor.goto_first_child() {
            loop {
                let field = cursor.field_name();
                let child = cursor.node();
                let own = depth == 0
                    && (field == Some("receiver")
                        || (field == Some("name") && child.utf8_text(source).ok()? == def.name));
                let intrinsic = field == Some("name")
                    && node.kind().starts_with("jsx_")
                    && child.kind() == "identifier"
                    && source.get(child.start_byte())?.is_ascii_lowercase();
                if child.is_named() && !own && !intrinsic {
                    self.references(
                        def,
                        source,
                        record,
                        child,
                        binding || binds(node.kind(), field),
                        depth + 1,
                    )?;
                }
                if !cursor.goto_next_sibling() {
                    break;
                }
            }
        }
        Some(())
    }
}

pub(super) fn find(defs: &[Definition<'_>], source: &[u8]) -> Option<Hint> {
    if defs.len() < 4 {
        return None;
    }
    let mut names = Names::default();
    for (i, def) in defs.iter().enumerate() {
        if names
            .ids
            .insert((def.owner, def.name.as_str()), i)
            .is_some()
        {
            return None;
        }
        if !def.owner.is_empty() {
            names.methods.insert(def.name.as_str());
        }
    }
    let mut edges = vec![Vec::new(); defs.len()];
    let mut incoming = vec![false; defs.len()];
    for (i, def) in defs.iter().enumerate() {
        names.references(
            def,
            source,
            &mut |j| {
                if i != j {
                    edges[i].push(j);
                    edges[j].push(i);
                    incoming[j] = true;
                }
            },
            def.node,
            false,
            0,
        )?;
    }

    // Visit callers first, then any cycles without an unreferenced entry.
    let mut seen = vec![false; defs.len()];
    let mut first = None;
    for start in (0..defs.len())
        .filter(|&i| !incoming[i])
        .chain(0..defs.len())
    {
        if seen[start] || edges[start].is_empty() {
            continue;
        }
        let line = defs[start].line();
        if let Some(other) = first {
            return (other != line).then_some(("groups", line.min(other), line.max(other)));
        }
        first = Some(line);
        let mut todo = vec![start];
        while let Some(i) = todo.pop() {
            if !seen[i] {
                seen[i] = true;
                todo.extend(&edges[i]);
            }
        }
    }
    None
}
