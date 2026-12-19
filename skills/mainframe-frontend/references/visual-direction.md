# Unslop visual direction

Design for the audience, task and actual product.

## Read the screen before changing it

Look at the rendered surface or the supplied screenshot when available. Find the
first thing the eye lands on, the primary action, and the information needed to
act. Name the location and consequence of each issue you intend to address.
For example, equal emphasis on three summary cards can hide the failed import
that needs attention. A weak hierarchy can justify a redesign even when every
control works. For a new screen, use real content and its intended reading
order to anticipate the same problems.

Polish localized issues. When the main task is buried, change the grouping,
reading order or layout before adjusting finishes. In a review, pair each
finding with the smallest correction and the visible difference to check.

## Give the design a reason to look that way

Check `.docs/DESIGN.md` and existing `DESIGN.md` at the package and
worktree roots. Apply guidance within its scope alongside a representative
sibling screen. When asked to document the design, update its existing
owner or use `.docs/DESIGN.md` for new shared guidance. Avoid duplicate copies.
Infer the rules behind the product's choices.
Which text carries the decision? Where does accent color mean action or
state? What separates groups, sets density and signals depth? Map those roles
to actual components and tokens. Resolve inconsistencies against the current
product and caller's brief. Treat external examples as references for a
specific decision. Leave their branding, assets and arbitrary values behind.

For a new visual direction, settle these choices from the brief and evidence.
Make routine design decisions without asking the caller to art-direct.

| Decision | Check |
| --- | --- |
| Audience and first read | What does this person need to recognize or do immediately? |
| Composition | Which real object, result or action anchors the screen? What can recede? |
| Visual language | Which type roles, color meanings, spacing and image treatment belong here? |
| Constraint | What must remain visible and usable in the hardest layout or state? |

When the composition is uncertain, compare plausible arrangements using the
same content. Choose the one that best supports the task. For a new system,
establish the hierarchy on one representative surface before repeating it.
Extract recurring roles into tokens and shared controls as they emerge.

For example, on an import monitor, show the latest failed run and its recovery
action together, with a distinctive stage-by-stage trace as the visual focus.
On a scheduling page, the timeline and its next open slot can supply the
character. In a dense operations view, put comparable records on a common
axis with actions near the relevant row. On a landing page, show the product
doing the promised work. Avoid transplanting a marketing hero into a work queue.

Try removing the logo. If swapping the title would fit a dozen products,
replace generic headlines, decorative stats and filler panels with concrete
content or remove them. Keep intentional brand details and established
conventions. A quieter screen still needs a recognizable point of view.

## Refine the visible result

Use project tokens and representative content.

- **Composition and spacing.** Give related content shared edges and tighter
  internal spacing. Use scale, placement, and density to separate primary and
  supporting information. Check for nested cards or repeated equal boxes that
  flatten the hierarchy.
- **Color and depth.** Make action, selection, and status distinct. Check
  contrast on the actual background and keep their meaning available without
  color alone. Question decorative gradients, glows, and borders where they
  compete with the content. Keep intentional brand expression.
- **Copy, type, and icons.** Use product-specific language, meaningful action
  verbs, units, and comparison periods. Remove filler and verify claims. Set
  distinct type roles, align icon boxes and comparable figures, and check
  wrapping with representative labels and data. At the rendered size, make
  sure display tracking keeps letter and word boundaries legible.
- **Language.** Verify actual glyph coverage, numbers, dates and long labels.
  Check line breaks and punctuation in CJK, joining and marks in Arabic,
  and isolate mixed-direction values in RTL. Mirror directional navigation
  where appropriate. Preserve the meaning of symbols and data.
- **Imagery, detail, and motion.** Prefer a meaningful product view, an
  existing local asset, or a visual made in code. Keep one detail that belongs
  to this product when it helps the task. Make motion explain cause, continuity,
  or feedback, and respect reduced motion. Keep keyboard focus visible.

Read [layout, type, and motion](layout-type-and-motion.md) for those decisions
and [flows and accessibility](flows-and-accessibility.md) where the design
affects access or interaction. Preserve meaningful labels and controls at
narrow widths and in dense, empty, or other affected states.

Use [browser verification](browser-verification.md) to check the first read,
next action and distractions against the baseline or brief. Revise or discard
a candidate that fares worse. Distinguish visual observations from measured
user performance.

Adapted from [Unslop by Damir Sokolovsky](https://github.com/heydamir/unslop/tree/896748a3220f50b16070b065941d9abba9e9b4f3)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). MAINFRAME
condensed and rewrote the visual method, kept project design systems and
accessibility constraints, and replaced service-dependent options with local
materials and verification.
