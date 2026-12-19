"""Preserve source offsets when jumping between lexical delimiters."""
import unittest

from test_code_quality import QUALITY as q


class MarkerRunTests(unittest.TestCase):
    def test_selective_matchers_keep_character_offsets_and_conservative_exclusions(self):
        shell = "cat <<'EOF'\n# TODO: hidden\nEOF\n# TODO: visible\n"
        self.assertEqual([r.line for r in q.scan_text(shell, ".sh")], [4])
        self.assertEqual([r.line for r in q.scan_text("let c = '/'; // TODO: visible", ".rs")], [1])
        self.assertIsNone(q._code_and_comments('auto x = R"(// TODO)";', ".cpp"))

    def test_long_ordinary_run_does_not_probe_every_character(self):
        class Counted(str):
            probes = 0

            def startswith(self, *args):
                self.probes += 1
                return super().startswith(*args)

        source = Counted(("let text = 1;\n" * 8000) + "// TODO: check\n")
        spans = []
        masked, rows = q._code_and_comments(source, ".ts", spans)
        self.assertEqual(rows, [(8001, "// TODO: check", "comment")])
        self.assertEqual(spans, [(len(source) - 15, len(source) - 1)])
        self.assertEqual(len(masked), len(source))
        self.assertLess(source.probes, 20)

    def test_delimiters_after_plain_text_keep_lines_and_offsets(self):
        for suffix, profile in q._LANG_PROFILES.items():
            delim = profile["line"][0]
            prefix = "α = 1\r\n" * 23
            comment = delim + " TODO: x"
            with self.subTest(suffix=suffix):
                spans = []
                source = prefix + comment + "\nend"
                masked, rows = q._code_and_comments(source, suffix, spans)
                self.assertEqual(rows, [(24, comment, "comment")])
                self.assertEqual(spans, [(len(prefix), len(source) - 4)])
                self.assertEqual(masked, prefix + " " * len(comment) + "\nend")
