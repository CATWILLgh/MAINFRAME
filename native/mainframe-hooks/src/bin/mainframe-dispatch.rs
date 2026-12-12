use std::process::ExitCode;

fn main() -> std::io::Result<ExitCode> {
    mainframe_hooks::run(|_, _| Ok(ExitCode::FAILURE))
}
