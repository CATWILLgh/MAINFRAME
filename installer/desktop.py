"""Desktop release ranges for the current bindings, separate from native evidence."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class DesktopRange:
    minimum: str
    reviewed: tuple[str, ...]

    def includes(self, version: str | None) -> bool:
        if not version or len(version) > 128:
            return False
        release, _, suffix = version.partition("-")
        parts = release.split(".")
        floor = self.minimum.split(".")
        if len(parts) != len(floor) or not all(re.fullmatch(r"0|[1-9][0-9]*", p) for p in parts):
            return False
        # Codex ships prerelease engines. A prerelease sorts below the same
        # stable release. ZCode's CFBundleVersion has four numeric fields.
        if release != version and (len(floor) != 3 or not re.fullmatch(r"(alpha|beta|rc)(\.[0-9]+)*", suffix)):
            return False
        actual = tuple(map(int, parts))
        minimum = tuple(map(int, floor))
        return actual > minimum or (actual == minimum and not suffix)

    def needs_review(self, version: str | None) -> bool:
        return version not in self.reviewed and self.includes(version)

    def evidence_prefix(self, version: str | None) -> str:
        return f"Expected from review of {self.reviewed[-1]}. " if self.needs_review(version) else ""


CODEX = DesktopRange("0.177.1", ("0.177.1", "0.177.4", "0.179.0-alpha.5.1"))
ZCODE = DesktopRange("4.2.0.11320", ("4.2.0.11320", "4.2.1.11467"))
DESKTOPS = {"codex": CODEX, "zcode": ZCODE}
