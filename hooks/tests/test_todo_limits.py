import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location('todo_limits', Path(__file__).resolve().parents[1] / 'mainframe-todo-limits.py')
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)
HEADINGS = ('Запланировано', 'На рассмотрении', 'Отложено', 'Отказались')
NOTE = '# Фильтры заказов\n\n## Суть\nЗапоминать выбор фильтров.\n\n## Ожидаемый результат\nВыбор сохраняется между посещениями.\n\n## Ограничения\nТолько список заказов.\n'


class TodoLimitsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / '.docs/todos').mkdir(parents=True)
        self.note = self.root / '.docs/todos/filters.md'
        self.note.write_text(NOTE)
        self.index = self.root / '.docs/todo'

    def index_text(self, summary='Сохранять фильтры списка заказов.', group=0, target='todos/filters.md'):
        return '# TODO\n\n' + '\n\n'.join('## ' + h + ('\n- ' + summary + ' [Подробнее](' + target + ')' if i == group else '') for i, h in enumerate(HEADINGS)) + '\n'

    def test_summary_boundary_counts_unicode_characters_without_link(self):
        self.assertIsNone(guard.check_write(str(self.root), str(self.index), self.index_text('я' * 500)))
        self.assertIn('500', guard.check_write(str(self.root), str(self.index), self.index_text('я' * 501)))

    def test_note_boundary_counts_all_content(self):
        exact = NOTE + 'я' * (5000 - len(NOTE))
        self.assertIsNone(guard.check_write(str(self.root), str(self.note), exact))
        self.assertIn('5000', guard.check_write(str(self.root), str(self.note), exact + 'я'))

    def test_note_structure_and_index_link_are_checked(self):
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.index), '# TODO\n'))
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.note), 'Как выше обсудили.'))
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.index), self.index_text(target='todos/missing.md')))
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.index), self.index_text(target='../outside.md')))

    def test_crlf_index_keeps_valid_headings_and_checks_changed_rows(self):
        crlf = self.index_text().replace('\n', '\r\n')
        self.assertIsNone(guard.check_write(str(self.root), str(self.index), crlf))
        self.index.write_bytes(crlf.encode())
        self.assertIn('500', guard.check_edit(str(self.root), str(self.index), 'Сохранять', 'я' * 501))
        self.assertIsNone(guard.check_write(str(self.root), str(self.index), self.index_text()))

    def test_index_title_checked_on_creation_or_change_only(self):
        untitled = self.index_text().removeprefix('# TODO\n')
        self.assertIn('# TODO', guard.check_write(str(self.root), str(self.index), untitled) or '')
        self.index.write_text(self.index_text())
        for content in (untitled, '# TODO\n' + self.index_text(), untitled + '# TODO\n'):
            with self.subTest(content=content):
                self.assertIn('# TODO', guard.check_write(str(self.root), str(self.index), content) or '')
        self.index.write_text(untitled)
        self.assertIsNone(guard.check_edit(str(self.root), str(self.index), 'Сохранять', 'Запоминать'))

    def test_add_over_existing_files_checks_new_content_and_retains_legacy_rows(self):
        legacy = self.index_text('я' * 501)
        self.index.write_text(legacy)
        def overwrite(path, content):
            body = ''.join('+' + line + '\n' for line in content.splitlines())
            patch = f'*** Begin Patch\n*** Add File: {path}\n{body}*** End Patch\n'
            return guard.check_patch(str(self.root), patch)

        self.assertIn('5000', overwrite('.docs/todos/filters.md', NOTE + 'я' * 5000) or '')
        self.assertIn('500', overwrite('.docs/todo', self.index_text('ю' * 501)) or '')
        self.assertIsNone(overwrite('.docs/todo', legacy + '\n'))
        self.assertIsNone(overwrite('.docs/todos/filters.md', NOTE))
        self.assertEqual(self.note.read_text(), NOTE)

    def test_unreadable_note_is_neutral_but_deleted_note_is_missing(self):
        self.note.write_bytes(b'\xff')
        self.assertIsNone(guard.check_write(str(self.root), str(self.index), self.index_text()))
        self.note.write_text(NOTE)
        patch_text = ('*** Begin Patch\n*** Delete File: .docs/todos/filters.md\n'
                      '*** Add File: .docs/todo\n' +
                      ''.join('+' + line + '\n' for line in self.index_text().splitlines()) +
                      '*** End Patch\n')
        self.assertIsNotNone(guard.check_patch(str(self.root), patch_text))

    def test_large_replacement_is_rejected_before_materializing(self):
        class Tracked(str):
            def replace(self, *args):
                raise AssertionError('oversized replacement was materialized')
        with patch.object(guard, '_read', return_value=Tracked('a' * 800_000)):
            self.assertIsNone(guard.check_edit(str(self.root), str(self.index), 'a', 'x' * 64, True))
            self.assertIn('5000', guard.check_edit(str(self.root), str(self.note), 'a', 'x' * 64, True))

    def test_declined_entry_requires_decision_in_linked_note(self):
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.index), self.index_text(group=3)))
        self.note.write_text(NOTE + '\n## Решение\nОтказались: существующий фильтр уже закрывает этот сценарий.\n')
        self.assertIsNone(guard.check_write(str(self.root), str(self.index), self.index_text(group=3)))

    def test_only_changed_rows_and_addressed_notes_are_validated(self):
        old = self.index_text('я' * 501)
        self.index.write_text(old)
        (self.root / '.docs/todos/unrelated.md').write_text('я' * 9000)
        self.assertIsNone(guard.check_write(str(self.root), str(self.index), old + '\n'))
        self.assertIsNone(guard.check_write(str(self.root), str(self.root / 'README.md'), 'x' * 9000))
        self.assertIsNone(guard.check_write(str(self.root), str(self.note), NOTE))

    def test_moving_a_row_into_declined_is_a_changed_entry(self):
        self.index.write_text(self.index_text())
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.index), self.index_text(group=3)))

    def test_note_edit_cannot_remove_existing_decline_reason(self):
        self.index.write_text(self.index_text(group=3))
        self.note.write_text(NOTE + '\n## Решение\nОтказались из-за дублирования существующей функции.\n')
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.note), NOTE))

    def test_combined_patch_validates_note_against_updated_index(self):
        old_index = self.index_text(group=3)
        old_note = NOTE + '\n## Решение\nОбдумано и отложено.\n'
        self.index.write_text(old_index)
        self.note.write_text(old_note)
        patch_text = ['*** Begin Patch']
        for path, before, after in (
            ('.docs/todo', old_index, self.index_text()),
            ('.docs/todos/filters.md', old_note, NOTE),
        ):
            patch_text.extend((f'*** Update File: {path}', '@@'))
            patch_text.extend('-' + line for line in before.splitlines())
            patch_text.extend('+' + line for line in after.splitlines())
        patch_text.append('*** End Patch')
        self.assertIsNone(guard.check_patch(str(self.root), '\n'.join(patch_text) + '\n'))

    def test_large_complete_note_does_not_bypass_limit(self):
        self.assertIsNotNone(guard.check_write(str(self.root), str(self.note), NOTE + 'я' * 1_000_001))

    def test_write_edit_and_patch_reject_same_overlong_note(self):
        self.assertIsNotNone(guard.check_edit(str(self.root), str(self.note), 'Запоминать выбор фильтров.', 'я' * 5001))
        patch = '*** Begin Patch\n*** Update File: .docs/todos/filters.md\n@@\n-Запоминать выбор фильтров.\n+' + 'я' * 5001 + '\n*** End Patch\n'
        self.assertIsNotNone(guard.check_patch(str(self.root), patch))

    def test_patch_accepts_note_then_index_in_one_operation(self):
        patch = '*** Begin Patch\n*** Add File: .docs/todos/new.md\n' + ''.join('+' + s + '\n' for s in NOTE.splitlines())
        patch += '*** Add File: .docs/todo\n' + ''.join('+' + s + '\n' for s in self.index_text(target='todos/new.md').splitlines()) + '*** End Patch\n'
        self.assertIsNone(guard.check_patch(str(self.root), patch))

    def test_symlinks_and_unresolved_edits_are_neutral_and_never_write(self):
        outside = self.root / 'outside.md'
        outside.write_text('private synthetic material')
        link = self.root / '.docs/todos/link.md'
        link.symlink_to(outside)
        self.assertIsNone(guard.check_write(str(self.root), str(link), 'x' * 9000))
        self.assertIsNone(guard.check_edit(str(self.root), str(self.note), 'absent', 'x' * 9000))
        self.assertIsNone(guard.check_patch(None, 'not a patch'))
        self.assertEqual(outside.read_text(), 'private synthetic material')
        self.assertEqual(self.note.read_text(), NOTE)

    def test_fifo_index_is_neutral_without_waiting_for_a_writer(self):
        os.mkfifo(self.index)
        script = """import importlib.util, sys
spec = importlib.util.spec_from_file_location('todo', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.check_edit(sys.argv[2], sys.argv[3], 'old', 'new') is None
from pathlib import Path
path = Path(sys.argv[3])
path.unlink()
path.write_text('old')
real_open = module.os.open
def swap_then_open(name, flags, *args):
    path.unlink()
    module.os.mkfifo(path)
    return real_open(name, flags, *args)
module.os.open = swap_then_open
assert module.check_edit(sys.argv[2], sys.argv[3], 'old', 'new') is None
"""
        subprocess.run([sys.executable, '-c', script, SPEC.origin, str(self.root), str(self.index)],
                       check=True, timeout=3)


if __name__ == '__main__':
    unittest.main()
