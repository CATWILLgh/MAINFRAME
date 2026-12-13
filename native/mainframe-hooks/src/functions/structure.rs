//! Collect disjoint, named definitions. A nested callback belongs to its
//! enclosing body, so one subtree never supplies both sides of a comparison.
use super::{javascript, only_child, receiver, MAX_FUNCTIONS, MAX_NAME_BYTES};
use std::collections::HashMap;
use tree_sitter::Node;

mod groups;
mod named;
pub(super) use named::named;

pub(super) type Hint = (&'static str, usize, usize);
const MAX_DEPTH: usize = 96;

struct Definition<'a> {
    name: String,
    owner: &'a str,
    receiver: Option<&'a str>,
    node: Node<'a>,
    body: Node<'a>,
}

impl Definition<'_> {
    fn line(&self) -> usize {
        self.node.start_position().row + 1
    }
}

fn definition<'a>(
    mut node: Node<'a>,
    source: &'a [u8],
    class: Option<&'a str>,
) -> Option<Definition<'a>> {
    let (name, owner, local) = match node.kind() {
        "method_declaration" => {
            let name = node.child_by_field_name("name")?.utf8_text(source).ok()?;
            let owner = receiver(node)?.utf8_text(source).ok()?;
            let parameter = only_child(node.child_by_field_name("receiver")?)?;
            let local = parameter
                .child_by_field_name("name")
                .and_then(|n| n.utf8_text(source).ok());
            (name.to_owned(), owner, local)
        }
        "method_definition" => (javascript::binding(node, source)?, class?, Some("this")),
        "variable_declarator" => {
            let name = javascript::binding(node, source)?;
            node = javascript::unwrap_value(node.child_by_field_name("value")?, source)?;
            if !matches!(
                node.kind(),
                "function_expression" | "generator_function" | "arrow_function"
            ) {
                return None;
            }
            (name, "", None)
        }
        "function_declaration" | "generator_function_declaration" => {
            let name = node.child_by_field_name("name")?.utf8_text(source).ok()?;
            (name.to_owned(), "", None)
        }
        _ => return None,
    };
    Some(Definition {
        name,
        owner,
        receiver: local,
        node,
        body: node.child_by_field_name("body")?,
    })
}

fn collect<'a>(root: Node<'a>, source: &'a [u8]) -> Option<Vec<Definition<'a>>> {
    let mut defs = Vec::new();
    let mut add = |item, class| {
        if let Some(def) = definition(item, source, class) {
            if root.kind() == "source_file" && def.name == "_" {
                return Some(());
            }
            if defs.len() == MAX_FUNCTIONS || def.name.len() + def.owner.len() > MAX_NAME_BYTES {
                return None;
            }
            defs.push(def);
        }
        Some(())
    };
    let mut cursor = root.walk();
    for mut node in root.named_children(&mut cursor) {
        if node.kind() == "export_statement" {
            let Some(decl) = node.child_by_field_name("declaration") else {
                continue;
            };
            node = decl;
        }
        let class = match node.kind() {
            "lexical_declaration" | "variable_declaration" => None,
            "class_declaration" | "abstract_class_declaration" => {
                let owner = node.child_by_field_name("name")?.utf8_text(source).ok()?;
                node = node.child_by_field_name("body")?;
                Some(owner)
            }
            _ => {
                add(node, None)?;
                continue;
            }
        };
        let mut children = node.walk();
        for item in node.named_children(&mut children) {
            add(item, class)?;
        }
    }
    Some(defs)
}

// Preserve node shape as well as tokens: a newline can change automatic
// semicolon insertion even when both bodies have identical leaf text.
#[derive(PartialEq, Eq, Hash)]
enum Token<'a> {
    Open(u16),
    Leaf(u16, &'a [u8]),
    Close,
}

fn encode<'a>(
    node: Node<'_>,
    source: &'a [u8],
    key: &mut Vec<Token<'a>>,
    depth: usize,
) -> Option<usize> {
    if depth > MAX_DEPTH {
        return None;
    }
    // PHP marks ?>...<?php as extra, but every byte of the inline output matters.
    let extra = node.is_extra();
    if extra && node.kind() != "text_interpolation" {
        return Some(0);
    }
    if extra || node.child_count() == 0 {
        key.push(Token::Leaf(node.kind_id(), &source[node.byte_range()]));
        return Some(1);
    }
    key.push(Token::Open(node.kind_id()));
    let mut cursor = node.walk();
    let mut tokens = 0;
    for child in node.children(&mut cursor) {
        tokens += encode(child, source, key, depth + 1)?;
    }
    key.push(Token::Close);
    Some(tokens)
}

fn clones<'a>(bodies: impl Iterator<Item = (usize, Node<'a>)>, source: &[u8]) -> Option<Vec<Hint>> {
    let mut hints = Vec::new();
    let mut first = HashMap::with_capacity(bodies.size_hint().0);
    for (line, body) in bodies {
        let mut key = Vec::new();
        if encode(body, source, &mut key, 0)? < 40 {
            continue;
        }
        let other = *first.entry(key).or_insert(line);
        let hint = ("clone", other, line);
        if other != line && hints.len() < 4 && !hints.contains(&hint) {
            hints.push(hint);
        }
    }
    Some(hints)
}

pub(super) fn analyze(root: Node<'_>, source: &[u8]) -> Option<Vec<Hint>> {
    if root.descendant_count() > 100_000 {
        return None;
    }
    let definitions = collect(root, source)?;
    let mut hints = clones(definitions.iter().map(|def| (def.line(), def.body)), source)?;
    if let Some(pair) = groups::find(&definitions, source) {
        hints.truncate(3);
        hints.push(pair);
    }
    Some(hints)
}

#[cfg(test)]
mod tests;
