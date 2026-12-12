//! Include receiver and parameter types even for a single declaration. Adding an
//! overload must not change the existing method's key.
use super::{child, Node, MAX_NAME_BYTES};

pub(super) fn identifier<'a>(n: Node<'_>, source: &'a [u8]) -> Option<&'a str> {
    let text = n.utf8_text(source).ok()?.trim_matches('`');
    (!text.is_empty()
        && text
            .chars()
            .all(|c| c.is_alphanumeric() || matches!(c, '_' | '$')))
    .then_some(text)
}

pub(super) fn callable(
    node: Node<'_>,
    base: &str,
    source: &[u8],
    params: &[&str],
) -> Option<String> {
    let mut name = String::new();
    if let Some(receiver) = node.child_by_field_name("receiver") {
        append_type(receiver, source, params, &mut name, 0)?;
        name.push_str("::");
    }
    name.push_str(base);
    append_bounds(node, source, params, &mut name)?;
    let args = match node.kind() {
        "function_declaration" | "secondary_constructor" => {
            child(node, "function_value_parameters")?
        }
        // A compact constructor inherits the enclosing record's component types.
        "compact_constructor_declaration" => {
            node.parent()?.parent()?.child_by_field_name("parameters")?
        }
        _ => node.child_by_field_name("parameters")?,
    };
    name.push('(');
    let mut vararg = false;
    for arg in args
        .named_children(&mut args.walk())
        .filter(|n| !n.is_extra())
    {
        match arg.kind() {
            "parameter_modifiers" => {
                vararg = arg.named_children(&mut arg.walk()).any(|n| {
                    n.kind() == "parameter_modifier" && n.utf8_text(source) == Ok("vararg")
                });
                continue;
            }
            "parameter" | "formal_parameter" | "spread_parameter" => {}
            _ => continue, // Kotlin defaults and Java's explicit receiver.
        }
        if !name.ends_with('(') {
            name.push(',');
        }
        if vararg {
            name.push_str("vararg ");
            vararg = false;
        }
        match arg.kind() {
            "parameter" => append_type(arg, source, params, &mut name, 0)?,
            "formal_parameter" => {
                append_type(
                    arg.child_by_field_name("type")?,
                    source,
                    params,
                    &mut name,
                    0,
                )?;
                if let Some(dims) = arg.child_by_field_name("dimensions") {
                    append_type(dims, source, params, &mut name, 0)?;
                }
            }
            _ => {
                let ty = arg
                    .named_children(&mut arg.walk())
                    .find(|n| !n.is_extra() && n.kind() != "modifiers")?;
                append_type(ty, source, params, &mut name, 0)?;
                name.push_str("[]");
            }
        }
    }
    name.push(')');
    Some(name)
}

// Two overloads taking T may differ only by its upper bound. Kotlin allows
// the same bound in the type parameter list or a trailing where clause.
fn append_bounds(node: Node<'_>, source: &[u8], params: &[&str], out: &mut String) -> Option<()> {
    let mut first = true;
    for kind in ["type_parameters", "type_constraints"] {
        let Some(list) = child(node, kind) else {
            continue;
        };
        for item in list
            .named_children(&mut list.walk())
            .filter(|n| !n.is_extra())
        {
            let id = child(item, "type_identifier")?;
            let mut cursor = item.walk();
            let mut bounds = item
                .named_children(&mut cursor)
                .filter(|n| !n.is_extra() && n.start_byte() >= id.end_byte())
                .peekable();
            if bounds.peek().is_none() {
                continue;
            }
            out.push(if first { '<' } else { ',' });
            first = false;
            append_type(id, source, params, out, 0)?;
            out.push(':');
            for bound in bounds {
                append_type(bound, source, params, out, 0)?;
            }
        }
    }
    if !first {
        out.push('>');
    }
    Some(())
}

// Walk only type syntax. Discard annotations (including arguments), parameter
// names, comments and formatting. Never include a default expression.
fn append_type(
    n: Node<'_>,
    source: &[u8],
    params: &[&str],
    out: &mut String,
    depth: usize,
) -> Option<()> {
    if depth > 64 || out.len() > MAX_NAME_BYTES {
        return None;
    }
    if n.is_extra() || matches!(n.kind(), "annotation" | "marker_annotation") {
        return Some(());
    }
    if n.kind() == "parenthesized_type" {
        if let Some(inner) = super::super::only_child(n)
            .filter(|v| matches!(v.kind(), "user_type" | "nullable_type"))
        {
            return append_type(inner, source, params, out, depth + 1);
        }
    }
    if n.child_count() == 0 {
        let token = match n.kind() {
            "type_identifier" | "identifier" => identifier(n, source)?,
            _ => n.utf8_text(source).ok()?,
        };
        if !token
            .chars()
            .all(|c| c.is_alphanumeric() || "_$.,?<>[]()&*-".contains(c))
        {
            return None;
        }
        let word = |c: char| c.is_alphanumeric() || matches!(c, '_' | '$');
        if token.starts_with(word) && (out.ends_with(word) || out.ends_with('?')) {
            out.push(' ');
        }
        if matches!(token, ">" | ")") && out.ends_with(',') {
            out.pop();
        }
        if n.kind() == "type_identifier" && !out.ends_with('.') {
            if let Some(i) = params.iter().rposition(|p| *p == token) {
                out.push_str(&format!("#{i}"));
                return Some(());
            }
        }
        out.push_str(token);
    } else {
        for part in n.children(&mut n.walk()) {
            if (n.kind() == "parameter" && matches!(part.kind(), "simple_identifier" | ":"))
                || (n.kind() == "type_bound" && part.kind() == "extends")
            {
                continue;
            }
            append_type(part, source, params, out, depth + 1)?;
        }
    }
    Some(())
}
