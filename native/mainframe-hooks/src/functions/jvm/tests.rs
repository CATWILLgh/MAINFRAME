use crate::functions::parse;

#[test]
fn java_records_overloads_and_local_owners() {
    let source = br#"record Pair(int a, int b) {
    Pair { if (a < 0) throw new Error(); }
    Pair(int n) { this(n,n); }
    @Label(
        "private")
    public <T> void set(@Key("hidden") final T value, String x[], int... more) {
        class Local { void run() {} }
        Object obj = new Object() { void run() {} };
    }
    void set(long n) {}
}
interface Source { void skip(); default void run() {} }
enum Mode { FAST { void go() {} }; void go() {} }"#;
    assert_eq!(
        parse("java", source).unwrap(),
        [
            ("Pair.<init>(int,int)".into(), 2, 1),
            ("Pair.<init>(int)".into(), 3, 1),
            ("Pair.set(#0,String[],int[])".into(), 6, 4),
            ("Pair.set(#0,String[],int[]).Local.run()".into(), 7, 1),
            ("Pair.set(long)".into(), 10, 1),
            ("Source.run()".into(), 12, 1),
            ("Mode.FAST.go()".into(), 13, 1),
            ("Mode.go()".into(), 13, 1),
        ]
    );
}

#[test]
fn equivalent_java_signatures() {
    for s in [
        "class A<T> { <U> void f(T t, U... b) {} }",
        "class A<X> { <Y> void f(A<X> this, X item, final Y[] rest) {} }",
    ] {
        assert_eq!(
            parse("java", s.as_bytes()).unwrap(),
            [("A.f(#0,#1[])".into(), 1, 1)]
        );
    }
}

#[test]
fn kotlin_extensions_expression_bodies_and_local_functions() {
    let source = br#"class Service {
    @Label("hidden")
    suspend fun String?.load(n: Int = 0) =
        run {
            fun parse() = n
            parse()
        }
    fun Int.load(n: (Int)) {}
    companion object { fun create() = Service() }
    class Nested { fun load() {} }
    constructor(text: String): this() {}
}
fun <T> List<T>.firstItem(fn: (item:T) -> Boolean) = first(fn)
val obj = object : Source { override fun run() {} }
"#;
    assert_eq!(
        parse("kotlin", source).unwrap(),
        [
            ("Service.String?::load(Int)".into(), 3, 5),
            ("Service.String?::load(Int).parse()".into(), 5, 1),
            ("Service.Int::load(Int)".into(), 8, 1),
            ("Service.Companion.create()".into(), 9, 1),
            ("Service.Nested.load()".into(), 10, 1),
            ("Service.<init>(String)".into(), 11, 1),
            ("List<#0>::firstItem((#0)->Boolean)".into(), 13, 1),
        ]
    );
}

#[test]
fn opaque_contexts_never_steal_a_member_identity() {
    let source = br#"class X {
  init { fun load() {} }
  val id: String get(){ fun load(){}; return "" }
  fun `a test with private text`() {}
  fun load() {}
}
"#;
    assert_eq!(
        parse("kotlin", source).unwrap(),
        [("X.load()".into(), 5, 1)]
    );
}

#[test]
fn long_expressions_do_not_hide_siblings_or_recover_invalid_syntax() {
    let src = format!("class X {{ int f() {{return {}0;}} }}", "1+".repeat(500));
    assert_eq!(
        parse("java", src.as_bytes()).unwrap(),
        [("X.f()".into(), 1, 1)]
    );
    assert!(parse("java", b"class A { void ok() {} void fail( }").is_none());
    assert!(parse("kotlin", b"fun ok() {}\nfun fail(").is_none());
}

#[test]
fn bounds_distinguish_overloads_without_parameter_spelling() {
    let kt = b"fun <T: List<Int>> send(to: T) {}\nfun <S> send(dest: S) where S: Set<Int> {}";
    assert_eq!(
        parse("kotlin", kt).unwrap(),
        [
            ("send<#0:List<Int>>(#0)".into(), 1, 1),
            ("send<#0:Set<Int>>(#0)".into(), 2, 1),
        ]
    );
    let java = b"class A { <T extends List<Integer>> void send(T t) {} <T extends Set<Integer>> void send(T t) {} }";
    assert_eq!(
        parse("java", java).unwrap(),
        [
            ("A.send<#0:List<Integer>>(#0)".into(), 1, 1),
            ("A.send<#0:Set<Integer>>(#0)".into(), 1, 1),
        ]
    );
}
