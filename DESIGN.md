---
name: PaperLens — The Illustrated Textbook
description: Ivory pages, a reading serif and one "lens" blue; the colour of a surface says what kind of text it holds.
colors:
  ink: "#161e2e"
  ink-soft: "#2b364b"
  muted: "#4b576c"
  paper: "#f7f6f1"
  paper-2: "#f0efe8"
  surface: "#ffffff"
  surface-2: "#fcfcf9"
  line: "#d9dbd3"
  line-strong: "#b4b9ad"
  control-edge: "#6f798e"
  lens: "#2547c9"
  lens-deep: "#1a339a"
  lens-wash: "#e8eefc"
  lens-edge: "#b4c3ee"
  marker: "#ffe08a"
  ok-ink: "#1d5c3a"
  ok-wash: "#e2f3e8"
  ok-edge: "#9fd2b3"
  amber-ink: "#7a4a00"
  amber-wash: "#fdf0d5"
  amber-edge: "#e3c27a"
  danger: "#9b2c2c"
  danger-wash: "#fbe4e4"
  danger-edge: "#e3a3a3"
  neutral-wash: "#e9e8e1"
typography:
  display:
    fontFamily: "Source Serif 4, Iowan Old Style, Georgia, serif"
    fontSize: "clamp(2.25rem, 4.4vw, 3.5rem)"
    fontWeight: 600
    lineHeight: 1.08
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Source Serif 4, Iowan Old Style, Georgia, serif"
    fontSize: "2rem"
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: "-0.015em"
  reading:
    fontFamily: "Source Serif 4, Iowan Old Style, Georgia, serif"
    fontSize: "clamp(1.2rem, 1.6vw, 1.35rem)"
    fontWeight: 400
    lineHeight: 1.65
  body:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
    letterSpacing: "0.06em"
  data:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
rounded:
  sm: "4px"
  md: "8px"
  lg: "14px"
  pill: "999px"
spacing:
  xs: "0.25rem"
  sm: "0.5rem"
  md: "1rem"
  lg: "1.5rem"
  xl: "2.25rem"
  xxl: "3.5rem"
components:
  button-primary:
    backgroundColor: "{colors.lens}"
    textColor: "{colors.surface}"
    rounded: "{rounded.md}"
    height: "44px"
    padding: "0 1.5rem"
  button-primary-hover:
    backgroundColor: "{colors.lens-deep}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "40px"
    padding: "8px 14px"
  chip-kind-plain:
    backgroundColor: "{colors.lens-wash}"
    textColor: "{colors.lens-deep}"
    rounded: "{rounded.pill}"
    padding: "2px 12px"
  panel-plain:
    backgroundColor: "{colors.lens-wash}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "1rem 1.5rem"
  panel-caution:
    backgroundColor: "{colors.amber-wash}"
    textColor: "{colors.amber-ink}"
    rounded: "{rounded.md}"
    padding: "1rem 1.5rem"
  card:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
    padding: "1.5rem"
  input-text:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "16px 18px"
---

# Design System: PaperLens — The Illustrated Textbook

> Replaces the "Warm Paper Report" system recorded before the redesign (see git history). Source of truth for values:
> the `:root` block of `frontend/app/globals.css`. Chosen under the user's instruction to
> proceed; the user may redirect.

## Overview

**Creative North Star: "The Illustrated Textbook"**

A good textbook for someone new to a field does three things at once: it shows you the diagram first, it explains in plain sentences set in a reading serif, and it never lets you forget that the authors' own words are a page-turn away. PaperLens is that textbook, generated per paper. The page is ivory, the explanation is set like a book, diagrams are plates with a clear frame, and **colour carries one job: saying what kind of text you are reading.**

**The text-kind system (the product's honesty rule, made visible):**
- **White page** with a plain border = the paper's own words and objects (original equation, table, figure, evidence quote), labelled **From the paper**.
- **Lens-blue wash** = plain-words explanation written by AI from the paper, labelled **In plain words**, with a check badge.
- **Amber wash** = not checked / partly supported / an illustration that is not a claim from the paper.
- **Marker yellow** = the one thing to look at right now (the active equation term, a selected glossary term).

**Directions considered (the choice was made on use scene, not taste):**
1. **The Illustrated Textbook (chosen).** Daylight, long reading, a non-expert slowly building understanding. Serif prose, ivory, one blue. Fits the reference's clarity without copying it.
2. *Night Observatory* (dark UI, luminous diagrams). Striking, but people read papers for long stretches in daylight and the paper's own figures are black-on-white; rejected on the physical use scene.
3. *Field Guide* (loud editorial colour per chapter). Memorable, but chapter colours would compete with the colour that carries the original / plain-words / unchecked distinction; rejected.

**Key Characteristics:**
- Ivory page, white cards, hairline borders; depth only from one soft shadow on plates and the source panel.
- Serif for reading and headings, sans for controls and labels, mono only for data and symbols.
- Nothing under 12px; reading text is 1.2-1.35rem at a 62ch measure.
- Full borders and tints only: no one-sided accent bars.
- Motion is limited to state changes (diagram step, hover lift) with an exponential ease-out; `prefers-reduced-motion` is honoured.

## Colors

One blue, one marker yellow, and three status families, over warm-neutral paper.

### Primary
- **Lens** (#2547c9): primary buttons, active chapter number, the active diagram node, focus ring. White on Lens is 7.4:1.
- **Lens Deep** (#1a339a): links, labels and text on Lens Wash (9.1:1).
- **Lens Wash** (#e8eefc) and **Lens Edge** (#b4c3ee): the plain-words surface and its border.

### Neutral
- **Ink** (#161e2e) text; **Ink Soft** (#2b364b) secondary text; **Muted** (#4b576c) captions (6.7:1 on Paper).
- **Paper** (#f7f6f1) page; **Paper 2** (#f0efe8) wells, table headers, diagram canvas; **Surface** (#fff) cards; **Line** (#d9dbd3) dividers.
- **Control Edge** (#6f798e): borders of inputs and outlined controls (≥3:1 on white, paper and paper-2).

### Status
- **OK** (#1d5c3a on #e2f3e8), **Amber** (#7a4a00 on #fdf0d5), **Danger** (#9b2c2c on #fbe4e4), each with an edge colour; all text pairs ≥ 6.2:1.

### Named Rules
**The Kind-of-Text Rule.** A surface's colour must match the kind of text on it: white = from the paper, lens wash = plain words, amber = unchecked or illustrative. Never put AI text on white without the "In plain words" label.

**The One Marker Rule.** Marker yellow marks only the current focus of an interaction. It is never decoration.

## Typography

**Reading / Headline:** Source Serif 4 (variable, self-hosted in `frontend/public/fonts`). **UI / Labels:** IBM Plex Sans. **Data / Symbols:** IBM Plex Mono.

### Hierarchy
- **Display** (serif 600, clamp 2.25-3.5rem, 1.08, -0.02em): library title.
- **Headline** (serif 600, 2rem, 1.15): walkthrough and chapter titles.
- **Reading** (serif 400, 1.2-1.35rem, 1.65, max 62ch): chapter text, takeaways, captions, analogies (italic).
- **Body** (sans 400, 0.9375rem, 1.55): controls, notices, tables.
- **Label** (sans 600, 0.8125rem, +0.06em, uppercase): card labels only, never above a heading that repeats them.
- **Data** (mono, 0.8125rem): numeric table cells (right-aligned, tabular), symbols.

## Layout

Library: one column, max 1120px. Paper page in **walkthrough mode**: header, a view switch (**Guided walkthrough | Reader**), then `chapter rail 236px | chapter column`, with the Original paper panel as a third column from 1181px and a bottom sheet below 981px. The paper outline appears only in Reader mode. Phone (<900px): the rail becomes a horizontally scrolling chip row; <760px layouts are single column. Spacing follows `--space-1…7` (0.25-3.5rem); sections breathe with 2.25-3.5rem.

## Elevation & Depth

Flat by default. Two shadows: `shadow-1` (`0 1px 2px / 0 6px 18px` at 6-7% ink) for plates, active chapter, source panel; `shadow-2` for the evidence drawer and the narrow-window source sheet.

## Shapes

8px controls and callouts, 14px cards and plates, 999px pills. Borders are 1px; control borders use Control Edge. No one-sided borders on rounded boxes.

## Components

- **Primary button**: lens fill, white 600 text, 44px, 8px radius; hover Lens Deep; focus 3px lens ring.
- **Secondary / evidence buttons**: outlined (Control Edge / Lens), 40px and 32px pill; hover Lens Wash.
- **View switch**: segmented control, active segment lens fill.
- **Chapter rail**: numbered items; active item is a white plate with Lens number.
- **Text-kind row**: `In plain words` pill + "written by AI from the paper" + check badge (ok / amber / danger).
- **Plates (widgets, figures, tables)**: white card with a Paper-2 title band; inside, an original (surface-2) well and a plain-words (lens wash) well.
- **Diagram nodes**: white, 1.5px ink border, 10px radius; active node fills Lens with a Lens Wash halo; others dim to 40%.
- **Tables**: sticky Paper-2 header with a 2px ink rule, hover row Lens Wash, numeric cells mono and right-aligned.
- **Original paper panel**: Paper-2 well, white page image with shadow, page input plus previous/next buttons, Escape closes.

## Do's and Don'ts

### Do:
- **Do** label every AI-written text "In plain words" and show its check state next to it.
- **Do** keep a visible 3px Lens focus ring on every control and honour reduced motion.
- **Do** use the shared surface classes (card, plain, caution, pill) before writing a new surface.

### Don't:
- **Don't** put a bar down one side of a rounded box, or add a kicker above a heading that repeats it.
- **Don't** introduce a hex value that is not a token; add the token first.
- **Don't** let the model emit CSS, HTML or widget data.
