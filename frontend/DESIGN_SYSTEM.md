# Website design system: "financial statement"

For `frontend/` only. The Android app has its own guide (see `../CLAUDE.md`). Values live in
`src/design/identity.css`; if this file and the CSS differ, the CSS is right.

**Where it applies today:** the dashboard and the sidebar shared by all signed-in pages. Other pages
still use the older tokens in `src/styles.css` (teal accent, Libre Franklin, rounded cards) until
each is converted, on request.

The public landing page (`/welcome`) uses the same faces and palette at marketing scale. It has its own
stylesheet, `src/pages/landing.css`, scoped to `.lp`; its copy is in `src/pages/landing/content.ts`. Its
stress figures (`stress.json`) are saved engine output for the synthetic company with seed 1004; update
them if the engine changes.

## Idea

The site should read like a well-set financial statement or rating report, not a card dashboard:
serif headings and figures, ink rules, square edges, dense aligned tables, colour reserved for
meaning.

## Typography

Both families are loaded in `index.html` from Google Fonts (no package dependency). Offline they
fall back to Georgia and the system sans.

| Role | Face | Size / weight |
|---|---|---|
| page title | Source Serif 4 | 1.75rem (1.55 phone) / 600, tracking -0.008em, line 1.2 |
| section heading | Source Serif 4 | 1.18rem / 600 |
| composite score | Source Serif 4 | 3.1rem / 600 |
| key figures, table scores | Source Serif 4 | 1.0-1.85rem / 600 |
| body and controls | IBM Plex Sans | 0.925rem / 400, line 1.5; controls 600 |
| labels and column heads | IBM Plex Sans | 0.74-0.78rem / 500-600, muted, sentence case |

All figures are tabular and lining. No letter-spaced capitals, no italic accent words.
Why not Inter or Geist: they are the neutral default of the templates studied, and the point is to
be recognisable. Source Serif 4 gives the voice; Plex keeps dense UI readable.

## Colour

| Token | Light | Dark | Use |
|---|---|---|---|
| `--fi-canvas` | `#f5f6f5` | `#0d1314` | page |
| `--fi-surface` | `#ffffff` | `#131b1c` | table sheets |
| `--fi-tint` | `#eef1f0` | `#192324` | hover, open row |
| `--fi-ink` / `--fi-muted` | `#121d1d` / `#53615f` | `#e7edeb` / `#97a7a4` | text |
| `--fi-rule` / `--fi-rule-strong` | `#d6dcda` / `#1c2b2b` | `#263334` / `#7f9390` | hairline / section rule |
| `--fi-brand` | `#0d4a52` | `#7cc2c4` | primary action, selection |
| `--fi-link` | `#0e5a64` | `#86c8ca` | links |
| `--fi-petrol` | `#0c333c` | same | sidebar |
| `--fi-amber` | `#e0a02a` | same | brand mark, current page, plate edge only |

Severity (always beside the word; band from the API's `severity`):

| Band (backend) | Light | Dark | On the petrol plate |
|---|---|---|---|
| Low, under 25 | `#27664a` | `#6fbd94` | `#7fd0a5` |
| Moderate, under 50 | `#805a0c` | `#d8aa45` | `#edc05c` |
| High, under 75 | `#a4461a` | `#e58d59` | `#f7a06b` |
| Critical, 75 and above | `#8e1b2c` | `#ec7482` | `#ff8d99` |

## Components

| Element | Style |
|---|---|
| page head | breadcrumb, serif title, one line, actions right, hairline below |
| section | serif heading and short description; space, not a box |
| sheet (`.panel`) | surface, 2px strong rule on top, hairline below, no radius or side borders |
| key figures | one ruled band, divided by hairlines |
| petrol plate | at most one per page, amber 3px top edge; the latest assessment |
| table | serif scores right-aligned, 600 column heads over a strong rule, hairline rows, tint hover |
| filters | text tabs with counts; the active one has a 3px brand underline |
| buttons | 3px radius; primary solid brand, secondary ink outline |
| severity | 3px upright rule and the word |
| position on scale | hairline track broken at 25, 50, 75 with a 3px marker |
| expand | thin chevron or the whole row, `aria-expanded` |
| sidebar | petrol, text only (no icons), serif group names, amber left edge for the current page |
| empty / error / loading | serif title for empty; left rule for error and notices; square skeleton bars |
| charts | labelled axes, hairline grid, severity colour only when the mark means severity |

## Adopting it on another page

1. Put `fi` on the page's root element (`identity.css` loads with the shell).
2. Use `.section-head`, `.panel`, `.btn`, `.sev` and the `--fi-*` tokens.
3. Put layout rules in a stylesheet beside the page, as `pages/dashboard.css` does.
4. Give its loading and error states the same root so they match.

Pages still to convert: Company management, Financial data entry, Risk assessment, Assessment
results, History, Reports, Audit, Authentication. (There is no Settings page yet.)

## Data honesty

Show only what the API returns. A missing value is "Not available", never zero. No invented trends,
benchmarks or percentage changes. Caveats and disclaimers stay visible.

## Motion

Values are never animated. Only a short page entrance, press feedback and the chevron turn, all off
under `prefers-reduced-motion` where they move.

## Responsive and accessibility

Sidebar becomes a top bar below 820px. One column below 1100px for split areas, below 900px for the
plate. Below 600px secondary columns hide, severity moves under the score, touch targets are about
40px, and the page never scrolls sideways. Keep text contrast at 4.5:1, visible focus, a skip link,
and a text equivalent for every graphic.

## Reference

The approved composition is the "Risk Desk" dashboard (approved 2026-12-05). This identity restyles
it and awaits the owner's approval.
