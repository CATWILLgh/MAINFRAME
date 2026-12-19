use super::{analyze, Hint};
use crate::functions::tree;

fn combined(language: &str, text: &str) -> Option<Vec<Hint>> {
    crate::functions::inspect(language, text.as_bytes())
}

#[test]
fn declared_clones_keep_literals_and_skip_ambiguous_names() {
    let body = "tick(); ".repeat(16);
    for (lang, start, decl, end, line) in [
        ("rust", "", "fn", "", 1),
        ("rust", "impl Store {\n", "fn", "\n}", 2),
        ("php", "<?php\n", "function", "", 2),
        ("php", "<?php class Store {\n", "function", "\n}", 2),
        ("java", "class Store {\n", "void", "\n}", 2),
        ("kotlin", "", "fun", "", 1),
        ("kotlin", "class Store {\n", "fun", "\n}", 2),
    ] {
        let text =
            format!("{start}{decl} a() {{ {body} }}\n{decl} b() {{ /* note */ {body} }}{end}");
        assert_eq!(
            combined(lang, &text),
            Some(vec![("clone", line, line + 1)]),
            "{lang}"
        );
        for negative in [
            text.replace(&body, "tick();"),
            text.replacen("tick()", "tick(1)", 1),
            text.replace("tick()", r#"emit("a b")"#)
                .replacen("a b", "a  b", 1),
            text.replace(" b()", " a()"),
        ] {
            assert_eq!(combined(lang, &negative), Some(vec![]), "{lang}");
        }
        assert_eq!(combined(lang, &(text + "{")), None, "{lang}");
    }
}

#[test]
fn clones_preserve_php_output_and_rust_attributes() {
    let body = "paint();".repeat(12);
    let php = format!(
        "<?php\nfunction a() {{ {body} ?>first<?php }}\nfunction b() {{ {body} ?>first<?php }}"
    );
    assert_eq!(combined("php", &php), Some(vec![("clone", 2, 3)]));
    for output in ["second", " first", "first "] {
        assert_eq!(
            combined("php", &php.replacen("first", output, 1)),
            Some(vec![])
        );
    }
    let rust = format!(
        "fn a() {{ {body} #[cfg(unix)] work(); }}\nfn b() {{ {body} #[cfg(windows)] work(); }}"
    );
    assert_eq!(combined("rust", &rust), Some(vec![]));
}

#[test]
fn nested_anonymous_and_ambiguous_bodies_do_not_supply_pairs() {
    let body = "tick(); ".repeat(16);
    for (lang, text) in [
        ("php", format!("<?php\nfunction Save() {{ {body} }}\nfunction save() {{ {body} }}")),
        ("php", format!("<?php\n$f = function () {{ {body} }};\nfunction save() {{ {body} }}")),
        ("java", format!("class A {{\nObject x = new B() {{ void run() {{ {body} }} }};\nvoid save() {{ {body} }}\n}}")),
        ("kotlin", format!("fun outer() {{\nfun a() {{ {body} }}\n}}\nfun b() {{ {body} }}")),
        ("rust", format!("fn outer() {{\nfn inner() {{ {body} }}\n}}\nfn b() {{ {body} }}")),
        ("rust", format!("fn a() {{ {body} }} fn small() {{}}\nfn b() {{ {body} }}")),
    ] {
        assert_eq!(combined(lang, &text), Some(vec![]), "{lang}");
    }
}

#[test]
fn split_inspectors_remain_language_local() {
    use crate::functions::{inspect_kotlin, inspect_systems, inspect_web};
    assert_eq!(inspect_systems("kotlin", b""), None);
    assert_eq!(inspect_systems("bash", b""), None);
    assert_eq!(inspect_kotlin("rust", b""), None);
    assert_eq!(inspect_web("java", b""), None);
    assert_eq!(inspect_web("css", b""), None);
}

fn inspect(language: &str, text: &str) -> Option<Vec<Hint>> {
    let grammar = match language {
        "go" => tree_sitter_go::LANGUAGE,
        "js" => tree_sitter_javascript::LANGUAGE,
        "ts" => tree_sitter_typescript::LANGUAGE_TYPESCRIPT,
        "tsx" => tree_sitter_typescript::LANGUAGE_TSX,
        _ => unreachable!(),
    };
    let tree = tree(grammar.into(), text.as_bytes()).expect("valid synthetic file");
    analyze(tree.root_node(), text.as_bytes())
}

#[test]
fn clones_keep_token_values_and_syntax() {
    let body = r#"const y = clean(x, "a b"); const z = y + 3;
    if (z > 7) { log(y, z); } else { report("missing", x); } return finish(z)"#;
    for (replacement, expected) in [
        (
            body.replace("= clean", "= /* note */\nclean"),
            vec![("clone", 1, 3)],
        ),
        (body.replace("a b", "a  b"), vec![]),
        (body.replace(" + ", " - "), vec![]),
        (body.replace("report", "record"), vec![]),
        (body.replace("return ", "return\n"), vec![]),
    ] {
        let text = format!("function f(x) {{ {body} }}\nclass C {{ g(x) {{ {replacement} }} }}");
        assert_eq!(inspect("js", &text).unwrap(), expected);
    }
}

#[test]
fn groups_have_distinct_entry_points_and_multiple_members() {
    let text = "package p
func (s *Store) save() {}
func (s *Store) Write() { s.save() }
func format() {}
func Render() { format() }
func ignored() {}
";
    assert_eq!(inspect("go", text).unwrap(), [("groups", 3, 5)]);
    for body in ["format()", "save := format; save()"] {
        let bridge = text.replace("s.save()", &format!("s.save(); {body}"));
        assert!(inspect("go", &bridge).unwrap().is_empty());
    }
}

#[test]
fn repeated_method_names_are_scoped_to_go_receivers() {
    let text = "package p
func (s *Store) Save() { s.write() }
func (s *Store) write() {}
func (b Buffer) Save() { b.write() }
func (b Buffer) write() {}
";
    assert_eq!(inspect("go", text).unwrap(), [("groups", 2, 4)]);
    for replacement in [
        "var other Buffer; other.write()",
        "{ s := Buffer{}; s.write() }",
    ] {
        assert!(inspect("go", &text.replace("s.write()", replacement))
            .unwrap()
            .is_empty());
    }
}

#[test]
fn strongly_connected_functions_still_form_one_group() {
    let text = "function f() { g() }
function g() { f() }
function p() { q() }
function q() { p() }
";
    assert_eq!(inspect("ts", text).unwrap(), [("groups", 1, 3)]);
    let bridge = text.replace("q() }", "q(); return { g } }");
    assert!(inspect("ts", &bridge).unwrap().is_empty());
}

#[test]
fn jsx_and_callback_references_join_components() {
    let text = "export const List = React.memo((p: Props) => <Row/>);
const Row = () => <div/>;
function clean(x: string) { return x.trim(); }
export function save(xs: string[]) { return xs.map(clean); }
";
    assert_eq!(inspect("tsx", text).unwrap(), [("groups", 1, 4)]);
    assert!(
        inspect("tsx", &text.replace("<Row/>", "<Row onClick={save}/>"))
            .unwrap()
            .is_empty()
    );
}

#[test]
fn ambiguous_calls_and_tiny_wrappers_do_not_make_hints() {
    for tail in [
        "function render(other) { return other(); }",
        "function render() { const other = get(); return other(); }",
        "function render() { return obj.other(); }",
        "function render() { return other(); } function other() {}",
        "const render = function other() { return other(); };",
        "function render() { return <other/>; }",
        "function render() { const {other} = obj; return other(); }",
    ] {
        let text = format!("function load() {{ return read(); }}\nfunction read() {{}}\nfunction other() {{}}\n{tail}");
        assert!(inspect("js", &text).unwrap().is_empty());
    }
}

#[test]
fn receiver_shadowing_and_unresolved_method_calls_are_ambiguous() {
    let go = "package p
func first() { read() }
func read() {}
func s() {}
func (s Store) Render() { s.write() }
";
    assert!(inspect("go", go).unwrap().is_empty());
    let js = "class C {
    run() { this.step() }
    step() {}
}
function read() {}
function load() { read() }
";
    assert_eq!(inspect("js", js).unwrap(), [("groups", 2, 6)]);
    for replacement in [
        "other.step()",
        "function inner() { this.step() }",
        "this.step(); this[method]()",
    ] {
        assert!(inspect("js", &js.replace("this.step()", replacement))
            .unwrap()
            .is_empty());
    }
}

#[test]
fn empty_and_trivial_helpers_are_not_clones() {
    for text in [
        "function a() {}\nfunction b() {}",
        "const a = () => h(1);\nconst b = () => h(1);",
        "function a() { /* foo */ return 3 }\nfunction b() { return 3 }",
    ] {
        assert!(inspect("js", text).unwrap().is_empty());
    }
}

#[test]
fn clone_output_is_bounded_and_in_source_order() {
    let mut text = String::from("package p\n");
    for i in 0..10 {
        let body = format!("y := clean(x, {i}); z := y + 3; if z > 7 {{ log(y, z) }} else {{ report(x) }}; return finish(z)");
        text.push_str(&format!(
            "func f{i}(x int) int {{ {body} }}\nfunc (s Store) g{i}(x int) int {{ {body} }}\n"
        ));
    }
    assert_eq!(
        inspect("go", &text).unwrap(),
        [
            ("clone", 2, 3),
            ("clone", 4, 5),
            ("clone", 6, 7),
            ("clone", 8, 9)
        ]
    );
}

#[test]
fn no_partial_result_on_excess_depth_or_count() {
    let deep = format!(
        "function x() {{ return {}1{} }}",
        "(".repeat(200),
        ")".repeat(200)
    );
    assert!(inspect("ts", &deep).is_none());
    let many = (0..1025)
        .map(|i| format!("function f{i}() {{}}\n"))
        .collect::<String>();
    assert!(inspect("js", &many).is_none());
    let wide = format!("function x() {{ return [{}] }}", "0,".repeat(50_000));
    assert!(inspect("js", &wide).is_none());
}
