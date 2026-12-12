use super::{analyze, Hint};
use crate::functions::tree;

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
