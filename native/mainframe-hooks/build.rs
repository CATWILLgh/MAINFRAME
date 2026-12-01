use std::env;
use std::process::Command;

fn main() {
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
