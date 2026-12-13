//! Join validated declarations to their exact block nodes in the same parse.
//! Walk declaration containers only, never callbacks, local functions or initializers.
use super::{clones, Hint, Node, MAX_DEPTH};
use crate::functions::Function;
use std::collections::HashMap;

pub(in crate::functions) fn named(
    language: &str,
    root: Node<'_>,
    source: &[u8],
    declarations: impl FnOnce() -> Option<Vec<Function>>,
) -> Option<Vec<Hint>> {
    if root.descendant_count() > 100_000 {
        return None;
    }
    let mut rows = declarations()?;
    let mut names = HashMap::new();
    if language == "php" {
        for (name, _, _) in &mut rows {
            name.make_ascii_lowercase();
        }
    }
    for (name, _, _) in &rows {
        *names.entry(name.as_str()).or_insert(0) += 1;
    }
    // A validated signature and its syntax node end on the same closing
    // brace. Reject overlaps and ties instead of guessing from a nearby line.
    let mut ends = HashMap::new();
    collect(root, &mut ends, 0)?;
    let mut previous_end = 0;
    let mut bodies = Vec::new();
    for (index, (name, line, length)) in rows.iter().enumerate() {
        let end = line + length - 1;
        let overlaps =
            *line <= previous_end || rows.get(index + 1).is_some_and(|next| next.1 <= end);
        previous_end = previous_end.max(end);
        if overlaps || names[name.as_str()] != 1 {
            continue;
        }
        if let Some(&Some(body)) = ends.get(&end) {
            let declaration = body.parent()?;
            if declaration.start_position().row < *line && *line <= body.start_position().row + 1 {
                bodies.push((*line, body));
            }
        }
    }
    clones(bodies.into_iter(), source)
}

fn collect<'a>(
    scope: Node<'a>,
    ends: &mut HashMap<usize, Option<Node<'a>>>,
    depth: usize,
) -> Option<()> {
    if depth > MAX_DEPTH {
        return None;
    }
    for node in scope.named_children(&mut scope.walk()) {
        let body = match node.kind() {
            "function_item" | "function_definition" => node.child_by_field_name("body"),
            "method_declaration" if depth > 0 => node.child_by_field_name("body"),
            "function_declaration" => node.named_children(&mut node.walk()).find(|child| {
                child.kind() == "function_body" && child.child(0).is_some_and(|c| c.kind() == "{")
            }),
            "mod_item"
            | "impl_item"
            | "trait_item"
            | "declaration_list"
            | "namespace_definition"
            | "compound_statement"
            | "trait_declaration"
            | "class_declaration"
            | "interface_declaration"
            | "record_declaration"
            | "object_declaration"
            | "companion_object"
            | "class_body"
            | "interface_body" => {
                collect(node, ends, depth + 1)?;
                continue;
            }
            _ => continue,
        };
        let Some(body) = body else { continue };
        ends.entry(body.end_position().row + 1)
            .and_modify(|v| *v = None)
            .or_insert(Some(body));
    }
    Some(())
}
