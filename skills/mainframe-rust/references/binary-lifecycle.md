# Keep a standalone binary inexpensive to maintain

Compare recurring costs over the expected lifetime. Count supported OS,
architecture, libc and CPU requirements, signing, distribution, updates and
who owns rebuilds. A single executable can still require shared libraries,
data files or a host runtime. Check on a clean supported target without the
development environment. Avoid hidden network access, persistent state and
background services.

Keep dependencies minimal. Preserve the source revision, locked dependency
graph, toolchain, features, target and build command. Use the existing release
route to tie each artifact to its inputs and verify integrity against trusted
metadata. Verify reproducibility separately if claiming byte-identical builds.

Version the caller contract where versions can diverge. Exercise supported
old and new combinations, missing or incompatible artifacts and an interrupted
update. Verify the packaged path through the real caller before switching.
Keep a known-good rollback compatible with retained data. Avoid replaying an
operation after partial effects.

Keep a runtime fallback only for a required failure mode. Test selection,
visibility and recovery. Once parity, target coverage and rollback are proven,
consider retiring duplicate code within scope. Retain independent regression
cases and rebuild instructions. Name the owner and review triggers such as
changed inputs, platform support, dependency advisories or a failed budget.
