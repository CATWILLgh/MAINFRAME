# Third-party material

## Native hook executable

The native hook release includes `native-hooks-licenses.zip` beside its four
executables. It contains the MAINFRAME license, upstream notices from the exact
locked Cargo packages, Rust standard library notices, and the Linux musl notice.
Keep that archive with the binaries when redistributing them.
[Release and verification guide](docs/installation/native-hook-releases.md)

Two published crates omit their MIT notices. The [release packer](native/release_licenses.py)
includes local copies from the exact source revisions. Recheck on upgrades.

- [tree-sitter-java 0.23.5](LICENSES/TreeSitterJava-MIT.txt) from
  [94703d5](https://github.com/tree-sitter/tree-sitter-java/blob/94703d5a6bed02b98e438d7cad1136c01a60ba2c/LICENSE)
- [tree-sitter-typescript 0.23.2](LICENSES/TreeSitterTypeScript-MIT.txt) from
  [f975a62](https://github.com/tree-sitter/tree-sitter-typescript/blob/f975a621f4e7f532fe322e13c4f79495e0a7b2e7/LICENSE)

## Frontend design references

[Visual direction](skills/mainframe-frontend/references/visual-direction.md)
adapts [Unslop by Damir Sokolovsky](https://github.com/heydamir/unslop/tree/896748a3220f50b16070b065941d9abba9e9b4f3)
under [CC BY 4.0](LICENSES/Unslop-CC-BY-4.0.txt). MAINFRAME rewrites the
review and typography guidance around existing product systems and accessible
interactions. The license accompanies the installed skill.

[Liquid Glass UI](https://liquidglass.onemorethink.dev/docs/layout) informed
control grouping, surface contrast and the separation of styling from behavior.
[Glisse](https://glisse.kelvinzhang.com/docs/skill) informed the review of
existing component APIs, state ownership and redundant styles during a restyle.
[DesignBookmark Motion](https://designbookmark.com/motion) informed the
interaction examples. MAINFRAME ties feedback to actual operation outcomes.
[GradientDeck UI](https://ui.gradientdeck.com/) informed the use of design
notes linking visual roles to actual product tokens and components.
No component code, artwork or renderer is bundled.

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

## Shipped software analysis

[MAINFRAME's analysis skill](skills/mainframe-leanrea/SKILL.md) adapts
tool guidance from [AICodeKing's LeanREA](https://github.com/aicodeking/leanrea/blob/09ba4aa0217f82cd880f855a60b877f59f39b22b/leanrea/SKILL.md)
and draws on [morluto's REA](https://github.com/morluto/rea/tree/0136ebe653758f11db35901526cbef1e5234191b/.agents/skills/reverse-engineer-anything)
for investigation, evidence, format handling and build comparison.
The [LeanREA notice](LICENSES/LeanREA-MIT.txt) and
[REA notice](LICENSES/REA-MIT.txt) accompany the installed skill.
MAINFRAME does not bundle the REA server or analysis engines.

## Go backend migration

[MAINFRAME's Go backend skill](skills/mainframe-go-backend/SKILL.md) adapts
incremental migration, coverage, replay and cutover practices from
[go-anything](https://github.com/boracomet/go-anything/blob/b7b60c74eed8a8e7eb8a49435105085ea91a6edb/skills/go-anything/SKILL.md).
The [MIT notice](LICENSES/GoAnything-MIT.txt) accompanies the installed skill
and retains both upstream copyright notices. No upstream tools are bundled.

## Rust port evaluation

[MAINFRAME's Rust skill](skills/mainframe-rust/SKILL.md) adapts profiling,
replay and controlled benchmarking guidance from EL4CTEO's
[fast-anything skill](https://github.com/EL4CTEO/fast-anything/blob/27cb75353acedd90265336cb78297d2052f60275/skills/fast-anything/SKILL.md)
and [documentation](https://github.com/EL4CTEO/fast-anything/tree/27cb75353acedd90265336cb78297d2052f60275).
We use the MIT option. The [original notice](LICENSES/FastAnything-MIT.txt)
accompanies the installed skill. The upstream CLI is optional and is not bundled.

## Ponytail

The solution-selection guidance in [instructions/global.md](instructions/global.md)
was informed by [Ponytail](https://github.com/DietrichGebert/ponytail/tree/356918eba965ee1eac64bd3a7f0dd02108350de5).
DietrichGebert's [original MIT license and copyright notice](LICENSES/Ponytail-MIT.txt)
are preserved in this repository.

Other MAINFRAME code and instructions retain the repository's [MIT license](LICENSE).
