"""Pack the notices from the exact Cargo dependencies and Rust distribution."""

import json
from pathlib import Path
import subprocess
import sys
import zipfile


# These exact crate archives omit the upstream notice. Recheck on upgrades.
MISSING_NOTICES = {
    ("tree-sitter-java", "0.23.5"): "TreeSitterJava-MIT.txt",
    ("tree-sitter-typescript", "0.23.2"): "TreeSitterTypeScript-MIT.txt",
}


def main(destination: Path, musl_notice: Path):
    root = Path(__file__).resolve().parents[1]
    crate = root / "native/mainframe-hooks"
    metadata = json.loads(subprocess.check_output(
        ["cargo", "metadata", "--locked", "--format-version", "1"], cwd=crate,
    ))
    sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], cwd=crate, text=True).strip()
    rust_docs = Path(sysroot) / "share/doc/rust"
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(root / "LICENSE", "mainframe/LICENSE")
        archive.write(musl_notice, "musl/copyright")
        archive.write(rust_docs / "COPYRIGHT-library.html", "rust/COPYRIGHT-library.html")
        for path in sorted((rust_docs / "licenses").glob("*.txt")):
            archive.write(path, "rust/licenses/" + path.name)
        for package in metadata["packages"]:
            if package["source"] is None:
                continue
            directory = Path(package["manifest_path"]).parent
            notices = sorted(path for path in directory.iterdir() if path.is_file()
                             and path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "UNLICENSE")))
            fallback = MISSING_NOTICES.get((package["name"], package["version"]))
            if not notices and fallback:
                archive.write(root / "LICENSES" / fallback,
                              f"crates/{package['name']}-{package['version']}/LICENSE")
                continue
            if not notices:
                raise ValueError(f"No license file in locked package {package['name']}")
            # Some crates bundle separately licensed sources (e.g. Unicode tables).
            notices.extend(path for path in sorted(directory.rglob("*/LICENSE*")) if path.is_file())
            for path in notices:
                archive.write(path, f"crates/{package['name']}-{package['version']}/{path.relative_to(directory)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
