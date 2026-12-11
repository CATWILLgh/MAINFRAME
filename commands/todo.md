# Capture or update a project idea

Run only on explicit user invocation. Record the idea or update following
this command in the same message. If absent, ask for it. Never take the idea
from conversation history, instructions or command setup. Capture alone
authorizes neither implementation nor diagnosis. Record investigation
questions for later unless diagnosis is also requested.

## Resolve the receiving project

Write only the active project worktree's `.docs/todo` and `.docs/todos/`.
Create missing paths and keep them versioned per worktree. No external
store, other checkout, new exclusions or silent force-add. Surface conflicting
tracking policy. Preserve unrelated edits and partial staging.

## Decide what to capture

Read the index and relevant candidate notes. Update semantic matches and
separate independently useful ideas even with shared keywords. Consolidate
repetition. Choose the group from expressed user intent.

| Index heading | Meaning |
| --- | --- |
| `## Запланировано` | The user decided this should be done; this is not implementation authorization |
| `## На рассмотрении` | The idea is being evaluated and no commitment has been made |
| `## Отложено` | Retained for later, with no current commitment to work on it |
| `## Отказались` | The user decided against it; explain the actual reason in the note |

Distinguish work dates from reconsideration dates. Clarify unclear meaning
or group before writing. Mark missing details without blocking capture.
Never invent requirements, agreement, rejection reasons or completion.

## Write a compact, self-contained record

Use UTF-8 Markdown even though the index has no extension. Its fixed structure is
`# TODO`, then the four headings above in that order. Entries are one physical
line each, under their group:

```text
- Сохранять выбранные фильтры списка заказов между посещениями. [Подробнее](todos/saved-order-filters.md)
```

The summary alone has 1–500 Unicode characters; the leading `- `, separating
space and final link are excluded. It must identify the requested work without
depending on the chat. Use a unique descriptive lowercase ASCII kebab-case
filename ending in `.md`; preserve existing filenames and links on ordinary updates.

Each note has at most **5000 Unicode characters in total**, including whitespace,
headings, links and the final newline. Write a self-contained title and these
nonempty sections, adapting the content rather than inventing detail:

```markdown
# Сохранение фильтров списка заказов

## Суть
Что нужно изменить и зачем это пользователю.

## Ожидаемый результат
Наблюдаемый результат, по которому понятно, что идея реализована.

## Ограничения
Существенные границы и неизвестные. Если пользователь не задал ограничений,
так и укажи; не придумывай их.
```

Keep group only in the index. Declined ideas require a nonempty `## Решение`
with the actual reason. Preserve useful rationale across changes. On explicit,
evidenced completion add observed result and date under `## Результат`, keep
the note and remove its index entry. Absence alone proves no completion.

Maintain one current description without chat history. Compress without
losing requirements or explicitly split independent work. Never truncate
or use continuation notes to evade limits.

## Verify the addressed change

Re-read immediately before editing to preserve concurrent work. Write the
note before adding or moving its row so links and rationale are available.
Use native edits covered by `mainframe-todo-limits` when available. Shell
writes may escape it. A silent or unavailable hook proves nothing. Verify
only changed rows, links and notes for lengths, structure, group and
self-contained meaning.

Return summary, group and note link or link the retained result for completed
work. Follow project checkpoint rules. No push or publication authority.
