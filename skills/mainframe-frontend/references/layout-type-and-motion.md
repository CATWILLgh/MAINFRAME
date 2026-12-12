# Layout, type, and motion

Build layout from content hierarchy and user priority. Reuse the project's spacing, breakpoint, container, and type systems. Choose responsive changes where content or interaction stops working rather than copying a framework breakpoint as product policy.

Give flex and grid children containing long content room to shrink. Keep meaningful content available through wrapping or bounded local scrolling. Avoid page-level horizontal overflow except for explicitly two-dimensional content. Fixed and sticky regions must not cover focused controls or final actions.

Reorder content for mobile. Move or remove lower-priority regions before shrinking readable text. Preserve navigation, primary action, drafts, selection, and a clear way back.

Create hierarchy through content order, spacing, scale, weight, contrast, alignment, and color. Keep long-form measure readable and inspect actual language and glyphs. Use tabular numerals where changing or aligned numbers benefit from them. Reserve monospaced type for content that needs it.

## Motion follows the interaction

- Keep the eye on the changed object. Move a single selection indicator
  between tabs, expand detail from its row or update feedback in place.
  Keep the action target and surrounding layout stable.
- Bind pending, success and failure to the actual operation. For example,
  show “Copied” only after the clipboard write succeeds. Handle rejection,
  rapid repeats and stale completions. Preserve focus and accessible feedback.
- Use project timing tokens and transition only intended properties. Prefer
  transform and opacity when they fit. Allow reversal from the current frame.
  Keep essential state changes legible with motion reduced or disabled.
  [Watch the transition](browser-verification.md) in both directions and
  measure layout-affecting motion on representative devices.

## Check the result

Inspect shared edges, baselines, icon boxes, wrapping, overflow, and vertical reachability in a normal, narrow, wide, and reduced-height view. Source values alone do not prove optical alignment.

Use [modern web guidance](modern-web.md) for container queries, newer sizing,
containment, and animation capabilities. Check the actual browser targets and
measure the affected work while preserving the intended layout and motion.
