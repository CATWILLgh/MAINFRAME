# Third-party material

## Native selection executable

The native hook release includes `native-hooks-licenses.zip` beside its four
executables. It contains the MAINFRAME license, upstream notices from the exact
locked Cargo packages, Rust standard library notices, and the Linux musl notice.
Keep that archive with the binaries when redistributing them.
[Release and verification guide](docs/installation/native-hook-releases.md)

## Modern Web Guidance

The frontend method was informed by
[GoogleChrome Modern Web Guidance](https://github.com/GoogleChrome/modern-web-guidance)
and its linked primary documentation. MAINFRAME does not vendor the upstream
skill or source tree.

The web hook uses AST/DOM/CSS parsers from the separately prepared
[`modern-web-guidance` npm package](https://www.npmjs.com/package/modern-web-guidance).
Its [Apache-2.0 license](https://github.com/GoogleChrome/modern-web-guidance-src/blob/main/LICENSE)
and bundled `THIRD_PARTY_NOTICES` remain intact in that package, including notices
for its embedded dependencies. Runtime preparation installs the official package
without modifying its files. Temporary research copies are removed after use.

The adapted rule program in `_WEB_RULES_PROGRAM` in
[`hooks/mainframe-code-quality.py`](hooks/mainframe-code-quality.py) is derived
from the upstream rule definitions and remains under
[Apache-2.0](LICENSES/Apache-2.0.txt). Its header identifies the source and
MAINFRAME modifications. The prepared upstream package supplies the same full
license and its bundled dependency notices alongside the installed hook runtime.

The standalone CSS path uses the separately installed Apache-2.0
[`cssomnom` parser](https://github.com/GoogleChromeLabs/cssomnom).
The managed package retains its original license.

Svelte template parsing uses the separately prepared official
[`svelte/compiler`](https://svelte.dev/docs/svelte/svelte-compiler), retaining
Svelte's MIT license and dependency notices in the unmodified npm package.

## Ponytail

The solution-selection guidance in [instructions/global.md](instructions/global.md)
was informed by [Ponytail](https://github.com/DietrichGebert/ponytail/tree/356918eba965ee1eac64bd3a7f0dd02108350de5).
DietrichGebert's [original MIT license and copyright notice](LICENSES/Ponytail-MIT.txt)
are preserved in this repository.

Other MAINFRAME code and instructions retain the repository's [MIT license](LICENSE).
