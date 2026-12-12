from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "mainframe-rg-short-replace.py"
SPEC = importlib.util.spec_from_file_location("rg_short_replace", SOURCE)
assert SPEC is not None and SPEC.loader is not None
DETECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DETECTOR)


class RgShortReplaceTests(unittest.TestCase):
    def test_quoted_separators_do_not_create_commands_or_split_options(self) -> None:
        for literal in ("';'", '";"', r"\;"):
            with self.subTest(literal=literal):
                self.assertIsNone(DETECTOR.advisory_message(f"printf %s {literal} rg -r help"))
                self.assertEqual(
                    DETECTOR.short_replace_options(f"rg -e {literal} -r replacement ."), ["-r"],
                )

    def test_detects_actual_short_replace_options(self) -> None:
        for command in (
            "rg -r replacement needle .",
            "rg -rn needle .",
            "rg -nr replacement needle .",
            "rg -rreplacement needle .",
            "/usr/local/bin/rg needle . -r replacement",
            "MODE=test command rg -r replacement needle .",
            "cd src && rg -r replacement needle .",
            "bash -lc 'rg -r replacement needle .'",
        ):
            with self.subTest(command=command):
                self.assertTrue(DETECTOR.short_replace_options(command))
                note = DETECTOR.advisory_message(command)
                self.assertIn("recursion is already the default", note or "")
                self.assertIn("was not blocked", note or "")
                self.assertIn("by this check", note or "")

    def test_newlines_and_comments_do_not_mix_command_arguments(self) -> None:
        for command in (
            "rg needle .\necho -r",
            "rg needle . # -r example",
            "echo ready;# rg -r example",
            "printf 'line\nrg -r replacement needle'",
            "echo ready \\\nrg -r example",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.advisory_message(command))
        for command in (
            "echo ready\nrg -r replacement needle .",
            "echo ready # 'comment\nrg -r replacement needle .",
            "rg -\\\nr replacement needle .",
            "rg 'a # b' -r replacement",
            "rg a#b -r replacement",
            r"rg a\ #b -r replacement",
        ):
            with self.subTest(command=command):
                self.assertEqual(DETECTOR.short_replace_options(command), ["-r"])

    def test_adjacent_shell_operators_preserve_commands(self) -> None:
        self.assertEqual(DETECTOR.short_replace_options("true &&(rg -r value foo)"), ["-r"])
        self.assertIsNone(DETECTOR.advisory_message("echo 'true &&(rg -r value foo)'"))

    def test_help_and_inert_examples_never_spend_a_notice(self):
        for command in ("rg --help -r nonsense", "rg --version -r data", "false && rg -r x",
                        "true || rg -r x", "exit 0; rg -r x",
                        "cat <<'DOC' > example.txt\nrg -r value foo\nDOC"):
            self.assertIsNone(DETECTOR.advisory_message(command))
        self.assertTrue(DETECTOR.advisory_message("rg -e --help -r value ."))
        self.assertTrue(DETECTOR.advisory_message("false && echo ok; rg -r value ."))

    def test_script_data_redirects_and_skipped_segments_are_not_commands(self):
        for command in ("bash script.sh -c 'rg -r value foo'", "bash -- script.sh -c 'rg -r value foo'",
                        "false && rg -r value foo; echo ok", "true || rg -r value foo\n", "rg pattern > -r",
                        "rg pattern > '-r'", "rg pattern > -r.log",
                        "false && rg -r value foo 'data; test'; echo ok",
                        "set -euo pipefail\ncat <<'DOC'\nrg -r value foo\nDOC",
                        "set -e\ncat <<'DOC' > guide.md\nrg -r value foo\nDOC",
                        "cat <<-'DOC'\n\trg -r value foo\n\tDOC", "cat <<DOC\nrg -r value foo\nDOC"):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.advisory_message(command))
        for command in ("bash -o pipefail -lc 'rg -r value foo'", "false && echo ok; rg -r value foo",
                        "false && echo 'ok; next'; rg -r value foo", "rg -r value foo>log",
                        "cat <<DOC\n$(rg -r value foo)\nDOC", "rg -r value foo > log"):
            self.assertTrue(DETECTOR.advisory_message(command))

    def test_literal_input_and_multiline_control_flow(self):
        action = "rg -r value foo"
        for command in ("rg pattern < '-r'", "rg -hr value foo",
                        "false &&\n    " + action, "true ||\n" + action, "pwd; false && " + action,
                        "printf '%s' '(intro)'\ncat <<'DOC' | wc -l\n" + action + "\nDOC",
                        "pwd\ncat <<'DOC'\n" + action + "\nDOC",
                        "cat <<'A'\nexample\nA\ncat <<'B'\n" + action + "\nB"):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.advisory_message(command))
        for command in ("rg -r value foo < -h", "rg -rhelp foo", "</dev/null " + action,
                        "true &&\n" + action, "false ||\n" + action, "echo 'false &&'; " + action,
                        "cat <<'DOC' | sh\n" + action + "\nDOC", "pwd\ncat <<'DOC'\nok\nDOC\n" + action):
            with self.subTest(command=command):
                self.assertTrue(DETECTOR.advisory_message(command))

    def test_only_plain_literal_cat_heredoc_is_inert(self) -> None:
        example = 'cat << "DOC"\nrg -r value foo\nDOC\n'
        self.assertIsNone(DETECTOR.advisory_message(example))
        self.assertEqual(DETECTOR.short_replace_options(example + "rg -nr value foo"), ["-nr"])
        for command in (
            "cat <<'DOC' | sh\nrg -r value foo\nDOC",
            "sh <<'DOC'\nrg -r value foo\nDOC",
            "cat <<DOC\n$(rg -r value foo)\nDOC",
            'sh -c "$(cat <<\'DOC\'\nrg -r value foo\nDOC\n)"',
            'sh -c "cat <<\'DOC\'\nrg -r value foo\nDOC" | sh',
        ):
            with self.subTest(command=command):
                self.assertEqual(DETECTOR.short_replace_options(command), ["-r"])

    def test_preserves_explicit_replace_and_other_option_values(self) -> None:
        for command in (
            "rg --replace replacement needle .",
            "rg --replace=replacement needle .",
            "rg -g -r needle .",
            "rg --glob -r needle .",
            "rg -e -r .",
            "rg --regexp -r .",
            "rg -- -r",
            "rg -g'*.py' needle .",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.advisory_message(command))

    def test_ignores_text_and_other_executables(self) -> None:
        for command in (
            "echo 'rg -r replacement needle .'",
            "printf '%s' 'rg -r replacement needle .'",
            "grep -r needle .",
            "my-rg -r replacement needle .",
            "python -c 'print(\"rg -r\")'",
        ):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.advisory_message(command))

    def test_malformed_or_missing_input_is_silent(self) -> None:
        for command in ("", "rg 'unterminated", "rg", "rg needle ."):
            with self.subTest(command=command):
                self.assertIsNone(DETECTOR.advisory_message(command))
        self.assertIsNone(DETECTOR.advisory_message(None))  # type: ignore[arg-type]

    def test_repeated_and_parallel_calls_are_stateless(self) -> None:
        command = "rg -rn needle ."
        expected = DETECTOR.advisory_message(command)
        self.assertIsNotNone(expected)
        self.assertEqual(DETECTOR.advisory_message(command), expected)
        with ThreadPoolExecutor(max_workers=16) as executor:
            results = list(executor.map(DETECTOR.advisory_message, [command] * 128))
        self.assertEqual(results, [expected] * 128)


if __name__ == "__main__":
    unittest.main()
