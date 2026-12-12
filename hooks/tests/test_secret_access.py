from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "mainframe-secret-access.py"
SPEC = importlib.util.spec_from_file_location("secret_access", SOURCE)
assert SPEC is not None and SPEC.loader is not None
DETECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DETECTOR)


class SecretAccessTests(unittest.TestCase):
    def test_blocks_only_standalone_get(self) -> None:
        for command in (
            "mainframe-secret get API_TOKEN",
            "command mainframe-secret get API_TOKEN",
            "/usr/local/bin/mainframe-secret get API_TOKEN",
            "MODE=test exec mainframe-secret get API_TOKEN",
        ):
            with self.subTest(command=command):
                reason = DETECTOR.decision_reason(command)
                self.assertIn("mainframe-secret copy NAME", reason or "")
                self.assertNotIn("API_TOKEN", reason or "")

        for command in (
            "mainframe-secret copy API_TOKEN",
            "mainframe-secret run API_TOKEN -- consumer",
            'consumer --token "$(mainframe-secret get API_TOKEN)"',
            "mainframe-secret get API_TOKEN | pbcopy",
            "echo mainframe-secret get API_TOKEN",
            "printf 'mainframe-secret get API_TOKEN'",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.decision_reason(command))

    def test_comments_and_stderr_do_not_change_stdout_or_expose_literal_set(self):
        for command in ("mainframe-secret get KEY # explanation", "mainframe-secret get KEY 2>/dev/null",
                        "mainframe-secret get KEY 2>&1", "mainframe-secret get KEY </dev/null",
                        "mainframe-secret set KEY value # don't echo"):
            with self.subTest(command=command):
                self.assertIsNotNone(DETECTOR.decision_reason(command))
        for command in ("mainframe-secret get KEY 2>/dev/null | pbcopy", "mainframe-secret get KEY>out",
                        "mainframe-secret get KEY >out 2>&1", "mainframe-secret get KEY '# literal'",
                        "mainframe-secret set KEY --prompt # don't echo"):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.decision_reason(command))

    def test_blocks_value_bearing_set_and_allows_protected_modes(self) -> None:
        for command in (
            "mainframe-secret set API_TOKEN literal-value",
            "mainframe-secret set API_TOKEN 'literal value'",
            'mainframe-secret set API_TOKEN "$(pbpaste)"',
            "command mainframe-secret set API_TOKEN literal-value extra",
        ):
            with self.subTest(command=command):
                reason = DETECTOR.decision_reason(command)
                self.assertIn("--clipboard", reason or "")
                self.assertNotIn("literal-value", reason or "")

        for command in (
            "mainframe-secret set API_TOKEN --clipboard",
            "mainframe-secret set API_TOKEN --prompt",
            "mainframe-secret set API_TOKEN",
            "mainframe-secret del API_TOKEN",
            "mainframe-secret list",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.decision_reason(command))

    def test_malformed_or_unrelated_input_is_silent(self) -> None:
        for command in (
            "",
            "secret",
            "mainframe-secret get",
            "mainframe-secret get API_TOKEN extra",
            "secret 'unterminated",
            "other-secret get API_TOKEN",
            "echo ok && mainframe-secret get API_TOKEN",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.decision_reason(command))

        self.assertIsNone(DETECTOR.decision_reason(None))  # type: ignore[arg-type]

    def test_protected_modes_ignore_real_comments_and_stderr_only(self):
        for suffix in (" # comment", " 2>/dev/null", " 2>> log # note", " >/dev/null 2>&1", " </dev/null",
                       " >/dev/null 2>/dev/null", " 2>&1", " 0< /dev/null > file", " 2>log >'file name'"):
            self.assertIsNone(DETECTOR.decision_reason("mainframe-secret set KEY --prompt" + suffix))
        for suffix in (" '#value'", r" \#value", "#value", " 2>log extra", " extra >/dev/null 2>&1", " '2>&1'",
                       " >/dev/null 2>/dev/null extra", " > 'log' '2>log'"):
            self.assertIsNotNone(DETECTOR.decision_reason("mainframe-secret set KEY --prompt" + suffix))

    def test_protected_set_ignores_following_shell_commands_but_not_quoted_arguments(self) -> None:
        for command in (
            "mainframe-secret set API_TOKEN --clipboard && echo done",
            "mainframe-secret set API_TOKEN --prompt; echo done",
            'mainframe-secret set API_TOKEN --clip"board"; echo done',
            "mainframe-secret set API_TOKEN --clipboard\necho done",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.decision_reason(command))
        for command in (
            "mainframe-secret set API_TOKEN literal-value && echo done",
            "mainframe-secret set API_TOKEN --clipboard extra-value && echo done",
            'mainframe-secret set API_TOKEN --clipboard ";"',
            "mainframe-secret set API_TOKEN --clipboard \\;",
            'mainframe-secret set API_TOKEN --clipboard "&&"',
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(DETECTOR.decision_reason(command))

    def test_protected_set_treats_stdout_redirect_as_shell_syntax(self) -> None:
        for mode, redirect in (
            ("--clipboard", ">/dev/null"),
            ("--clipboard", " > /dev/null"),
            ("--prompt", " >> 'fixture output.txt'"),
            ("--prompt", " > 'fixture>output.txt'"),
            ("--clipboard", " 1> fixture.txt && echo done"),
        ):
            with self.subTest(mode=mode, redirect=redirect):
                self.assertIsNone(DETECTOR.decision_reason(f"mainframe-secret set FIXTURE {mode}{redirect}"))

        for arguments in (
            "synthetic-extra > /dev/null",
            '--clipboard ">" /dev/null',
            r"--clipboard \> /dev/null",
            "--clipboard > /dev/null synthetic-extra",
        ):
            with self.subTest(arguments=arguments):
                reason = DETECTOR.decision_reason(f"mainframe-secret set FIXTURE {arguments}")
                self.assertIsNotNone(reason)
                self.assertNotIn("synthetic-extra", reason or "")

    def test_parallel_calls_are_stateless(self) -> None:
        commands = ["mainframe-secret get API_TOKEN", "mainframe-secret copy API_TOKEN"] * 64
        with ThreadPoolExecutor(max_workers=16) as executor:
            results = list(executor.map(DETECTOR.decision_reason, commands))
        self.assertEqual(sum(result is not None for result in results), 64)


if __name__ == "__main__":
    unittest.main()
