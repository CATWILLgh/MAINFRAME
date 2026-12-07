use std::env;
use std::process::Command;

fn main() {
    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("macos") {
        let out = std::path::PathBuf::from(env::var_os("OUT_DIR").expect("Cargo provides OUT_DIR"));
        let target = env::var("TARGET").expect("Cargo provides TARGET");
        let object = out.join("darwin.o");
        let source = "src/listeners/darwin.c";
        println!("cargo:rerun-if-changed={source}");
        let compile = Command::new("cc")
            .args([
                "-target", &target, "-O2", "-Wall", "-Wextra", "-Werror", "-c", source, "-o",
            ])
            .arg(&object)
            .status()
            .expect("macOS SDK compiler");
        assert!(
            compile.success(),
            "macOS process observation compilation failed"
        );
        let archive = Command::new("ar")
            .arg("rcs")
            .arg(out.join("libmf_observe.a"))
            .arg(object)
            .status()
            .expect("macOS SDK archiver");
        assert!(
            archive.success(),
            "macOS process observation archive failed"
        );
        println!("cargo:rustc-link-search=native={}", out.display());
        println!("cargo:rustc-link-lib=static=mf_observe");
        println!("cargo:rustc-link-lib=proc");
    }
    for source in [
        "build.rs",
        "build_witnesses.py",
        "../../installer/codex_hook.py",
        "../../hooks/mainframe-subagent-selection.py",
    ] {
        println!("cargo:rerun-if-changed={source}");
    }
    let status = Command::new("python3")
        .args(["-B", "build_witnesses.py"])
        .arg(env::var_os("OUT_DIR").expect("Cargo provides OUT_DIR"))
        .status()
        .expect("Python 3 is required to build the canonical selection responses");
    assert!(
        status.success(),
        "canonical selection response generation failed"
    );
}
