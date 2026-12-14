---
name: TripMate AI
description: One request, six agents, one checked plan; an Indian travel-poster planner on warm paper.
colors:
  indigo-900: "#062f31"
  indigo-800: "#083f40"
  indigo-700: "#155456"
  indigo-600: "#247270"
  indigo-400: "#528980"
  indigo-300: "#a8c4bc"
  wash-200: "#fbfaf5"
  wash-300: "#e4efeb"
  rule: "#ceddd6"
  ink: "#102e2d"
  ink-2: "#354b47"
  ink-3: "#52635f"
  on-indigo: "#f5faf8"
  on-indigo-2: "#c5dbd5"
  madder: "#b23a2b"
  madder-on-indigo: "#ffb4a6"
  haldi: "#e0a422"
  haldi-hover: "#ecb53a"
  haldi-deep: "#7a5200"
  haldi-wash: "#f7ecd0"
  leaf: "#2f6b4f"
  teal: "#006e64"
  paper: "#fffbf2"
typography:
  display:
    fontFamily: "Poster, Georgia, serif"
    fontSize: "min(6.45vw, 122px)"
    fontWeight: 400
    lineHeight: 1.08
    letterSpacing: "-0.045em"
    fontFeature: "tnum"
  headline:
    fontFamily: "Poster, Georgia, serif"
    fontSize: "clamp(2.2rem, 3.6vw, 3.5rem)"
    fontWeight: 400
    lineHeight: 1.04
    letterSpacing: "-0.025em"
    fontFeature: "tnum"
  title:
    fontFamily: "DM, Segoe UI, system-ui, sans-serif"
    fontSize: "1.15rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.01em"
    fontFeature: "tnum"
  body:
    fontFamily: "DM, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "tnum"
  lead:
    fontFamily: "DM, Segoe UI, system-ui, sans-serif"
    fontSize: "1.15rem"
    fontWeight: 400
    lineHeight: 1.6
    fontFeature: "tnum"
  label:
    fontFamily: "DM, Segoe UI, system-ui, sans-serif"
    fontSize: "1.15rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.01em"
    fontFeature: "tnum"
rounded:
  block: "3px"
  fine: "2px"
  pill: "99px"
spacing:
  xs: "0.35rem"
  sm: "0.5rem"
  md: "0.75rem"
  lg: "1rem"
  xl: "1.5rem"
  section: "2.25rem"
components:
  button-primary:
    backgroundColor: "{colors.haldi}"
    textColor: "{colors.ink}"
    rounded: "{rounded.block}"
    padding: "0.7rem 1.15rem 0.6rem"
  button-primary-hover:
    backgroundColor: "{colors.haldi-hover}"
  button-primary-disabled:
    backgroundColor: "{colors.indigo-600}"
    textColor: "{colors.on-indigo-2}"
  button-quiet:
    backgroundColor: "{colors.indigo-700}"
    textColor: "{colors.on-indigo}"
    rounded: "{rounded.block}"
    padding: "0.7rem 1.15rem 0.6rem"
  button-quiet-hover:
    backgroundColor: "{colors.indigo-600}"
  button-ghost:
    textColor: "{colors.on-indigo}"
    rounded: "{rounded.block}"
    padding: "0.4rem 0.75rem 0.3rem"
  button-ghost-hover:
    backgroundColor: "{colors.indigo-700}"
  composer-input:
    backgroundColor: "{colors.indigo-800}"
    textColor: "{colors.on-indigo}"
    rounded: "{rounded.block}"
    padding: "0.7rem 0.8rem 0.55rem"
  decision-band:
    backgroundColor: "{colors.indigo-800}"
    textColor: "{colors.on-indigo}"
    rounded: "{rounded.block}"
    padding: "0.9rem 0.9rem 0.9rem 1.25rem"
  agent-block:
    textColor: "{colors.indigo-300}"
    rounded: "{rounded.block}"
    size: "42px"
  agent-block-working:
    backgroundColor: "{colors.haldi-wash}"
    textColor: "{colors.indigo-800}"
  agent-block-done:
    backgroundColor: "{colors.indigo-800}"
    textColor: "{colors.wash-200}"
  tag-estimate:
    backgroundColor: "{colors.haldi-wash}"
    textColor: "{colors.haldi-deep}"
    rounded: "{rounded.fine}"
    padding: "0.05rem 0.4rem 0"
  budget-bar:
    backgroundColor: "{colors.wash-300}"
    rounded: "{rounded.fine}"
    height: "26px"
---

# Design System: TripMate AI

## Overview

**Creative North Star: "The Travel Poster Desk"** (redesign of Dec 2026; earlier Dabu-indigo notes below still describe the agent blocks and band)

The plan is printed, not conjured. An indigo-dyed shell holds the conversation and the one pending decision; a pale indigo-wash sheet is the cloth, and each of six agents is a carved block that leaves its impression on the sheet when it finishes. Mud-resist dabu printing supplies every material: indigo dye, a washed ground, madder red, haldi yellow, and a border repeated from the same blocks.

Density is a working document's, not a brochure's. Sections divide by indigo rules and type weight, never by boxed cards. Numbers are tabular and sit right-aligned so a group comparing on a laptop and one traveller on a phone read the same columns. Colour carries meaning: madder appears only when money is over the limit or something failed; haldi marks the action to take, estimates, and keyboard focus.

**Key Characteristics:**
- Two-surface world: indigo rail and decision band on a pale wash sheet.
- Rules and type weight structure the sheet; one filled block (the decision band) per screen.
- Six authored SVG block motifs, one per agent, reused as the progress strip, the wordmark and the printed border.
- Motion is printing: stamp, impression, border reveal. Nothing floats or bounces.
- DM Serif Display ("Poster") for big titles, DM Sans ("DM") for everything else; both self-hosted in `static/`, tabular numerals everywhere.
- The page ground is warm paper (`wash-200` #fbfaf5, `paper` #fffbf2 on the home page). This cream is chosen on purpose: it is the paper of the illustrated Indian travel posters the home page is built around, not a default off-white.

## Colors

A single deep teal (still named `indigo-*` in the CSS) in six depths on warm poster paper, with two mordant accents that each mean one thing.

### Primary
- **Dabu Indigo** (indigo-800): the rail, the decision band, finished agent blocks, the 2px rule over the itinerary, display headings, links, the printed border. Deeper `indigo-900` is the composer well; `indigo-700` / `indigo-600` are hover fills, inner rail rules and input strokes; `indigo-400` / `indigo-300` are budget segment three, legend separators and unprinted (dashed) blocks.

### Secondary
- **Haldi** (haldi): the primary action (Plan it, Approve plan, PDF), the active tab underline, the focus ring, text selection, the working-block stroke and the budget-retry ring. `haldi-hover` is its hover fill only.
- **Haldi Deep on Haldi Wash** (haldi-deep, haldi-wash): estimate tags, budget notes and the retry state text on the sheet, where raw haldi would fail contrast.

### Tertiary
- **Madder** (madder): over-budget bar segment, failed notes, errors, missing brief fields. On indigo it shifts to **Pale Madder** (madder-on-indigo) for the over-budget verdict and error messages so it stays legible.
- **Leaf** (leaf): the approved run number and the "live" price tag. Not named in the direction contract; the build added it as the confirmed/live signal and it is kept to those two uses.

### Neutral
- **Indigo Wash** (wash-200): the sheet ground and the colour cut into done blocks. `wash-300` is the empty budget track, rain track and table row rules.
- **Rule Blue** (rule): every section and column rule on the sheet.
- **Kashish Ink** (ink): body text, budget limit marker, text on haldi. `ink-2` secondary prose, `ink-3` labels, dates and sources.
- **On-Indigo** (on-indigo, on-indigo-2): primary and secondary text on the rail and band.

### Named Rules
**The One Meaning Rule.** Madder means over budget or failed, nothing else. Haldi means act here, estimate, or focus. Neither is ever decoration.

**The One Band Rule.** Only one filled indigo decision band exists on the sheet at a time; it carries the single pending decision.

## Typography

**Display Font:** Poster = DM Serif Display 400 / italic (with Georgia, serif): the home hero, gallery titles, postcards, trip title and intro title.
**Body Font:** DM = DM Sans variable 100-900 (with Segoe UI, system-ui).
**Label/Mono Font:** DM Sans (no mono; numerals are tabular via `font-variant-numeric: tabular-nums` on `:root`)

**Character:** a poster serif for the place names a traveller dreams about, and a plain geometric sans for every number and instruction. Both files and their licences live in `static/`.

### Hierarchy
- **Display** (700, clamp(2.6rem, 5vw, 4.75rem), 1): the empty-state promise only; indigo with an ink second line; `text-wrap: balance`.
- **Headline** (700, clamp(2.2rem, 3.6vw, 3.5rem), 1.04): the trip title.
- **Title** (700, 1.15-1.35rem): day headings (1.15rem), the band verdict (1.35rem, 1.15rem on phones).
- **Body** (400, 1rem, 1.5): chat, notes, table cells at .92-.98rem. Lead paragraph 1.15rem / 1.6, max 38rem.
- **Section heading** (700, 1.15rem, sentence case, `ink`): Budget check, Weather, Flights, Stay, Day by day. No uppercase tracked labels anywhere. Secondary metadata is never below .875rem (14px), at 500 in `ink-2` / `ink-3` / `on-indigo-2`.

### Named Rules
**The Tabular Rule.** Every number is tabular; money columns right-align with `white-space: nowrap`.

## Layout

A two-column app shell: a fixed indigo rail (380px, 340px at 1180px and below) and a scrolling sheet whose side padding is clamp(1.25rem, 3vw, 3rem). The sheet stacks, under the six-block progress strip: trip head (title and facts left, decision band right, printed border beneath), budget, a full-width weather row (one column per day), two ruled columns (**Getting there**: flight, train and bus with the chosen one marked; **Stay**), the day-by-day list (one row per day: date and title on the left, morning / afternoon / evening side by side), then two ruled lower columns. Below 860px every row stacks. Sections are 2.25rem apart.

Spacing is rem-based on a loose step (.35, .5, .75, 1, 1.5, 2.25rem). Button and input padding is deliberately bottom-light (e.g. .7rem top, .6rem bottom) to optically centre the text.

Responsive:
- **1180px and below:** progress strip wraps to 3x2; trip head stacks; weather spans full width above flights and stay.
- **860px and below:** single column, page scrolls; chat history capped at 46vh; progress strip becomes a sticky row of six blocks with labels visually hidden; all columns stack with top rules; the decision band fixes to the bottom edge (.75rem inset) and the sheet reserves 8rem beneath.
- **1181px and up:** day grid uses one column per day (`--n`, default 4).
- **Print:** rail, progress strip and band actions are hidden; the sheet prints flat.

## Elevation & Depth

Flat by default. Depth comes from the two-surface split (indigo rail against wash sheet) and from rule weight, not shadows.

### Shadow Vocabulary
- **Band lift** (`box-shadow: 0 12px 30px -18px rgba(20, 31, 66, .85)`): the decision band only, so it reads as lying on the sheet; it matters most when fixed on phones.
- **Second impression ring** (`box-shadow: 0 0 0 3px wash-200, 0 0 0 5px haldi`): an agent block that the Budget Agent sent back for another pass.
- **Segment cut** (`inset 2px 0 0 wash-200`): separates adjacent budget segments.

### Named Rules
**The Rules-Not-Boxes Rule.** Sheet sections are framed by 1px `rule` lines and type weight; the itinerary and brief lists take a 2px indigo top rule. No bordered or filled cards on the sheet.

## Shapes

Near-square corners, as cut wood: 3px on blocks, buttons, inputs, the band and user messages; 2px on tags, tracks and the focus ring; a 99px pill only for the saved-run count. Diamonds (8px squares rotated 45deg) mark the chosen option and list bullets. Pending states use a 1.5px dashed stroke (unprinted block, unprinted budget bar, waiting rows); printed states are solid.

## Components

### Buttons
- **Shape:** near-square (3px).
- **Primary:** haldi fill, ink text, 700 weight, icon left or right; hover `haldi-hover`; active presses down 1px; disabled turns indigo-600 with a progress cursor and a nudging arrow.
- **Quiet:** indigo-700 fill on the band for the secondary export (Calendar); hover indigo-600.
- **Ghost:** transparent with a 1px indigo-600 stroke on the rail (New trip, example prompts); hover fills indigo-700, stroke indigo-400.

### Inputs / Fields
- **Style:** the composer textarea sits in an indigo-900 well, indigo-800 fill, 1px indigo-600 stroke, haldi caret.
- **Focus:** the stroke turns haldi (replaces the global outline).

### Navigation
- **Tabs (Chat / Saved runs):** text tabs on the rail, on-indigo-2 at rest, on-indigo when hovered or selected; selected takes a 2px haldi underline. Roving tabindex, arrow keys switch.
- **Saved runs:** ruled list rows of run number, destination (turns haldi on hover) and total.

### Agent Progress Strip (signature)
Six 42px authored SVG blocks with name and state. Unprinted: dashed indigo-300 outline. Working: haldi stroke on haldi-wash, breathing. Done: solid indigo with the motif cut in wash, stamped in. Again: the done block plus the haldi second-impression ring and haldi-deep state text.

### Decision Band (signature)
Indigo block with a small on-indigo-2 context line, a bold verdict (pale madder when over budget) and up to two actions. States: agents at work, awaiting approval, approved with PDF and Calendar.

### Budget Bar
26px wash-300 track; segments drawn at exact rupee share in indigo-800 / 600 / 400; overspend in madder past a 2px ink limit marker that overhangs the track by 6px. A legend with 10px squares follows.

### Printed Border
A 12px strip filled with the `#p-band` pattern: the six blocks repeated at 10px in indigo-800. Sits under the intro and the trip head; reveals left to right on a fresh trip.

### Motion
One easing, `cubic-bezier(.16, 1, .3, 1)`. Hover and colour changes .2s; block colour .3s; budget segment widths .8s. Signature keyframes: **stamp** (.55s, scale 1.18 and blur to .94 to 1), **impress** (.7s, a section arrives from 25% opacity, 5px blur and 6px drop), **reveal** (1.1s, border clip from left), **breathe** (1.4s working pulse), **nudge** (send arrow while busy). Impress runs only when a section's content signature changes. `prefers-reduced-motion` collapses all animation and transition to .01ms.

### Accessibility
- Global focus ring: 3px haldi outline, 2px offset.
- Skip link to the sheet; the sheet takes focus after a run.
- Chat log is `aria-live="polite"`; the budget bar carries an `aria-label` with total and budget; all block SVGs are `aria-hidden`, with agent names in text (visually hidden on phones, still read).
- Every state that uses colour also says it in words (Within budget / Over by ₹..., estimate tag, Stopped).

### Trip form (the main way in)
The empty sheet is a plain form, not a chat prompt: From / To (with destination suggestions), Start date, Days and People steppers, Total budget with ₹25k / ₹50k / ₹1 lakh chips, interest chips (`aria-pressed`), an optional "Anything else?" line, and one large haldi **Plan my trip** button. Inputs are 3.1rem tall at 1.1rem text. The form turns its fields into one plain sentence and sends it through the same chat endpoint, always as a new trip; the chat stays for free text and changes. Errors are a single madder line that clears as soon as the user edits.

### Changing a plan
The decision band carries **Change** (quiet indigo) next to **Approve & save** (haldi). Change focuses the chat box with an example placeholder, so a change request is never hidden.

### Phone order
Below 860px the rail splits (`display: contents`): brand bar, then the sheet (form or plan, with the sticky pass strip), then the chat and status. The plan is always the first thing on a phone.

## Do's and Don'ts

### Do:
- **Do** take new surfaces from the two-surface split: indigo for conversation and decision, wash for the work sheet.
- **Do** divide sheet content with 1px `rule` lines and a 2px indigo top rule for lists of days or fields.
- **Do** reuse the six agent motifs for any agent reference; draw new motifs as carved, filled or 2px-stroked 24px SVGs.
- **Do** show empty sections as dashed, unprinted placeholders that name the agent who prints them.
- **Do** keep numbers tabular, right-aligned, in ₹ with Indian grouping.
- **Do** use stamp / impress / reveal for arrival motion and keep it inside reduced-motion handling.

### Don't:
- **Don't** use madder for anything but over budget, failure or missing input.
- **Don't** use haldi as decoration; it is action, estimate, focus or retry.
- **Don't** put bordered or filled cards on the sheet; the decision band is the only filled block there.
- **Don't** add a second decision band or a second primary button per decision.
- **Don't** add shadows beyond the band lift and the retry ring.
- **Don't** set text in a face other than DM Sans and DM Serif Display, or use proportional numerals.
