# urPost style guide (source of truth)

Version 1, 27 Nov 2026. Built from the approved "urPost Advent" prototype (https://claude.ai/artifact/UdxQ8UCf8Aft83NtJJ1sfD).
The visual guide with live examples and the white-label playground: https://claude.ai/artifact/Md5WcSXLhAvcN5uocBgxkA
When this file and the code disagree, this file wins; change this file first, then the code.

## Workspace revision · Dec 13, 2026

This revision takes precedence where earlier navigation and Home examples differ. Home, Services, Create, Calendar and Insights form the primary navigation. Settings lives in the phone header and desktop rail. Preserve the existing type, church accent, motion and contrast preferences. Keep editor controls within a comfortable reading width.

Use a single illustrated dawn over the water for the next service, a solid dark backdrop under white type, and a short countdown beside the scheduled time. Use a separate strip for the scheduled revision and required readiness checks. Reserve amber for action and red for failures or live signals. A later edit can wait for review while the scheduled revision remains ready. Place work requiring a decision alongside the next seven days on desktop and first on a phone. Label all simulations and keep practice separate from real operations.

## 1. Principles

1. **The church's week is the structure.** Screens are ordered by time (what's next, what's this week, what went out), not by system object.
2. **One loud thing per screen.** Home: the next service and its countdown. Control room: the clock. Everything else is quiet.
3. **Colour is meaning.** The brand colour (by default, the colour of the church season) is the only accent. Red means live or broken and nothing else. Green means done and fine. Amber means a person should look.
4. **Titles of services are set like titles of works:** italic display serif. Posts, labels and UI text are in the body sans.
5. **Every state says what to do next.** The headline states the situation ("Sunday is nearly ready."), and the main button is the one fix that's needed.
6. **Phone first, thumb first.** Primary actions sit low on phones (sheet buttons, floating Schedule button), sheets rise from the bottom and drag down to close. Desktop: left rail, sheets become a right drawer.
7. **Irreversible actions take effort.** Ending a live service is a two-second hold. Anything removable gets an Undo toast.

## 2. Colour

### 2.1 Brand colour (the accent)
One colour per organization, with a light-mode and dark-mode value and a "deep" value for the hero panel.

| Preset | Light `--brand` | Dark `--brand` | Deep `--hero-1` | When |
|---|---|---|---|---|
| Advent violet (default during Advent) | `#4B44C2` | `#B0AAFF` | `#2A2570` | Advent, Lent |
| Feast gold | `#8A5A00` | `#EDBE57` | `#3A2805` | Christmas, Easter |
| Ordinary green | `#2A6E4D` | `#86D3A6` | `#14382A` | Ordinary Time |
| Pentecost red | `#B03221` | `#FF927C` | `#4E1610` | Pentecost, martyrs |
| Custom | any | derived | derived | white label (section 6) |

"Follow the church year" (the default) picks the preset from the date in the organization's time zone: Advent (from the 4th Sunday before 25 Dec) violet; Christmas to Epiphany gold; Ordinary green; Lent (Ash Wednesday to Holy Saturday) violet; Easter to Pentecost eve gold; Pentecost Sunday red; then green. Compute dates in code (Easter by the anonymous Gregorian algorithm); never a network call.

### 2.2 Neutrals
| Token | Light | Dark |
|---|---|---|
| `--bg` (paper) | `#F4F4F0` | `#15141B` |
| `--surface` | `#FFFFFF` | `#1D1C25` |
| `--surface2` (sunk) | `#E9E9E3` | `#26252F` |
| `--line` | `#E0DFD8` | `#2D2C37` |
| `--ink` | `#1C1B22` | `#EEEDF3` |
| `--ink2` | `#55535E` | `#B4B2BF` |
| `--ink3` | `#8A8893` | `#7F7D8B` |

### 2.3 Semantic (never customizable)
| Token | Light | Dark | Meaning |
|---|---|---|---|
| `--live` / `--bad` | `#D42F22` | `#FF5D4F` | On air, failed, broken |
| `--ok` | `#1E7A53` | `#5BC99B` | Done, passed, sent |
| `--warn` | `#A25B00` | `#F2A647` | A person should look |
| `--warn-soft` | `#FBEFD9` | `#3A2A12` | Warning note background |
| `--ok-soft` | `#E1F1E8` | `#14321F` | Success note background |

### 2.4 Derived
- `--brand-soft` = brand mixed 9% into surface (light), 18% (dark). Selected rows, active nav pill, info notes.
- `--brand-ink` = brand adjusted until it reaches 4.6:1 on bg, surface and brand-soft (existing `readable()`).
- `--on-brand` = white or `#14121C`, whichever contrasts more (existing `onColor()`). If even that is under 4.5:1 (mid-tone custom colours such as `#E0442A`), the button fill becomes the brand shifted toward black or white until it reaches 4.5:1; the raw colour is kept for tallies and rings.
- Hero panel: `--hero-1` (deep) with a radial glow of the dark-mode brand at 40% from the top right; text `#F7F5FF`.

### 2.5 Control room
Always dark, whatever the mode: bg `#0E0D14`, panel `#17161F`, rule `#272533`, ink `#F2F0F7`, ink2 `#A6A3B4`, live `#FF4636`, ok `#4FD39A`, warn `#F4A946`. The ON AIR tally is a red block with a soft red glow.

## 3. Type

| Role | Default family | Used for |
|---|---|---|
| Display (`--display`) | Bodoni Moda (variable, optical size on) | Page titles (roman 600), service and sermon titles (italic 500), big numbers (countdown, clock, stats, date numerals) |
| Body (`--body`) | Hanken Grotesk (variable) | Everything else |

Scale (at text size 100%; all sizes in rem so the person's text-size setting scales them):

| Step | Size / line height | Use |
|---|---|---|
| Hero number | clamp(48px, 12.5vw, 92px) / .9 | Countdown |
| Clock | clamp(84px, 22vw, 200px) / .84 | Control room clock |
| Page title | clamp(34px, 6.4vw, 56px) / 1.02, -0.025em | One per page |
| Sheet title | clamp(28px, 6vw, 36px) / 1.04 | Sheet heads |
| Service title in a list | 18 to 20px italic / 1.15 | Rows, cues |
| Section heading | 17px 700 | "Needs you", "This week" |
| Body | 15px / 1.5 | Default |
| Small | 13px / 1.35 | Secondary lines, metadata |
| Micro | 12px 600-700 | Counts, ticks |

Rules: numbers that line up use `tabular-nums`. No all-caps labels in the app (the ON AIR tally and thumbnail kickers are the only caps). Headings use `text-wrap: balance`. Metadata is written as a sentence ("10:00 AM, Sunday service, public"), never joined with middle dots.

## 4. Shape, space, elevation

- Radius: controls 13px (small buttons 11px), chips 12px, rows inside a panel 0, panels 20px, hero 26px, sheets 24px (top corners on phone, all corners on the desktop drawer), thumbnails 12px.
- Spacing: 4px base; gaps 8, 10, 12, 14, 18, 22, 28, 36. Page gutter `max(16px, safe-area)`, 48px on desktop. Use grid/flex `gap`, not margins.
- Elevation: one shadow, `--shadow-1` = `0 1px 1px rgb(25 22 50/.05), 0 10px 28px -14px rgb(25 22 50/.22)` (dark: inset 1px highlight + `0 14px 30px -16px rgb(0 0 0/.7)`). Panels have it; rows inside panels don't. No borders on panels.
- Hit targets and control heights (Dec 7, 2026, Stephen's consistency rule): **two heights only**. Buttons, inputs, selects and icon buttons are 2.75rem (44 px at 100% text); small buttons, chips, tabs and segmented choices are 2.25rem (36 px). They scale with the person's text size. A label that doesn't fit wraps the row of buttons, never the button.
- Card padding: **one value**, 18 px (`--pad-card`). A card that holds a list of rows is `flush` (0) and its rows bring their own padding.

## 5. Components

**One component set (Phase 1, Dec 2026).** Screens use the shared pieces in `web/src/ui.tsx` and the classes in `styles.css` and never set their own padding, height, font or font size inline (`web/tests/check_styles.py` fails the build of a change that does). `PageHead` (eyebrow, title, one lede, actions), `Tabs` (every page with parts: Services, Posts, Studio, a service, Settings pages with parts), `Card` (`pad` or `flush`), `Line`/`.row` in a `.list`, `Sheet` (head stays put, body scrolls inside, never taller than the screen), `.btn`/`.btn.sm`. `web/tests/test_ui_audit.py` opens every page, tab and common sheet at 390 and 1280 wide, light and dark, 100% and 140% text, and fails on sideways scroll, an unpinned phone bar, a control of another height, a card of another padding, or a sheet that runs off the screen.


- **Buttons:** primary = ink fill (`--ink` on `--bg`); brand = `--brand` fill with `--on-brand`; quiet = `--surface2`; line = 1.5px inset line. Press: scale .97. Label says exactly what happens ("Sign in to Facebook", "Schedule service").
- **Tally:** a 10px rounded square before a row title: amber needs a look, brand waiting on approval, green done, red live (blinks).
- **Row:** tally or glyph, title (650) + one secondary line, trailing state text or chevron. Rows live inside one panel separated by 1px lines.
- **Running order (This week):** day column (weekday small, date numeral in display serif; today in brand), then cues: time (tabular), title, platform glyphs, state text.
- **Next-service hero:** state line with tally, italic title, one sentence of who and when, countdown, four readiness tiles (Recording, Words, Thumbnail, Channels), the single fix as the primary button, "See pre-flight" as the second. Faint giant date numeral as a watermark.
- **Segmented control:** sunk track, sliding white thumb (.32s). Short labels on phones.
- **Chips:** toggle with a brand ring and soft fill when on; multi-select chips show a check.
- **Sheet:** bottom sheet on phone (drag handle, drag down 110px to close), right drawer 500px on desktop with 12px inset. Header: state line, title, one sentence, round close button. Primary action at the bottom.
- **Notes:** warn (amber soft + amber circle), ok (green soft), info (brand soft). Title line + one sentence + optional button.
- **Pre-flight:** a numbered three-step sequence (day before, hour before, 15 minutes before; a true sequence, so numbers are allowed) and a checklist whose marks animate one by one when run.
- **Results:** three stat tiles (drops, off air for viewers, time to go live) and one on-air track per destination with red marks where it dropped.
- **Toast:** ink pill, bottom centre above the tab bar, optional Undo in the brand colour, 3 s (5 s with Undo).
- **Platform glyphs:** 18px rounded squares in each platform's colour (YouTube, Facebook, Instagram, Website).
- **Control room:** ON AIR tally, italic service title, the clock with "of 1:02:40", progress line with a knob, one card per destination (signal meter, drops, off air, behind clock, Stop/Rejoin), "What's happening" log newest first, comments with prayer requests (amber edge, Send to prayer team), hold-to-end.

## 6. White label

Two levels. Organization settings change the app for everyone in the church; person settings change it only for that person.

### 6.1 Organization (Settings › Appearance, owner/admin, stored server-side, sent with `/api/auth/me`)
- **Brand colour:** "Follow the church year" (default), one of the four presets, or Custom (one colour picker plus hex field). From one custom colour, code derives the dark-mode value (raise lightness until 4.6:1 on the dark surface), the deep hero value (lower lightness to about 18-22%), soft, ink and on-brand.
- **Guardrails, enforced in code:** if the custom colour is within ΔE 12 of the live red, show "This is close to the live colour. People may read it as 'on air'." and offer the nearest safe hue (still allow saving). Text uses `--brand-ink`, never the raw colour, so contrast is always at least 4.6:1.
- **Fonts:** a display font and a body font, each from a bundled list (self-hosted with fontsource, no third-party font requests). Display: Bodoni Moda (default), Playfair Display, Young Serif, Fraunces, Bricolage Grotesque, Montserrat. Body: Hanken Grotesk (default), Instrument Sans, Inter, Source Sans 3, Atkinson Hyperlegible, Nunito Sans. Optional: upload a .woff2 for display or body (stored as an org file, served from core, max 500 KB, falls back to the default if it fails to load).
- **Logo and name:** church logo (library image) shown in the rail and on the sign-in page; app name defaults to "urPost" and can be changed ("Harbor Light Media"). The "urPost" wordmark is replaced by the logo + name when set.
- **Preview before saving**, with "Back to urPost defaults".

### 6.2 Person (Settings › Appearance, everyone, stored per account; this browser as a fallback)
- Light, dark or match device.
- **Text size:** 90%, 100% (default), 112%, 125%, 140%, applied as the root font size so every rem scales. Layouts must not break at 140% at 390px.
- Reduce motion: follows the device, with an override.

### 6.3 What white label never changes
Semantic colours (live, ok, warn, bad), the control room palette, the rule that red means live, minimum hit sizes, and the contrast floor.

## 7. Mapping to the current code (urpost-core `web/src/theme.ts`, `styles.css`)

| Guide | Existing token | Change |
|---|---|---|
| Brand | `--brand`, `--brand-soft`, `--brand-ink`, `--on-brand` | Keep names; values from section 2 |
| Hero deep | `--hero-1`, `--hero-2` | Deep value; hero-2 = deep mixed 10% white |
| Paper, surfaces, line, ink | `--bg`, `--surface`, `--surface2`, `--surface3`, `--line`, `--line-strong`, `--ink`, `--ink2`, `--ink3` | New neutral values (one neutral base; drop warm/cool) |
| Gold accent | `--gold`, `--gold-ink`, `--gold-soft` | Becomes the warning/next accent only; no second brand accent |
| Display / body | `--display`, `--dw`, `--dt`, `--body` | Bodoni Moda / Hanken Grotesk defaults; org font choice fills these |
| Radius | `--r-s`, `--r-m`, `--r-l` | 11 / 13 / 20 (hero 26, sheet 24) |
| Chrome (rail) | `--chrome*` | Rail sits on paper (not solid); active item is a white panel with shadow |

The six presets in `THEMES` (hub, navy, ember, crimson, cobalt, forest) are replaced by: Church year, four season presets, Custom. A saved old preset maps to the nearest new one (hub/forest -> Ordinary green, navy/cobalt -> Advent violet, ember/crimson -> Pentecost red) so nobody's choice is lost. Thumbnails and posts keep their own brand kit colours, as now.

## 8. Writing
Plain, specific, active. Buttons name the action; toasts repeat it ("Scheduled for Sun 20 Dec at 10:00 AM"). Errors say what happened and what to do. No apologies, no "Submit", no em-dash asides, no middle-dot metadata.

## 9. Acceptance checks for the implementation
- Every screen at 390px and desktop, light and dark, at text size 100% and 140%, with each season preset and one custom colour (including a pale yellow and a near-red), no horizontal scroll and every text pair at 4.5:1 or better.
- Changing the org colour or fonts updates every signed-in person's app on their next load; the person's mode and text size never change for anyone else.
- A custom font that fails to load falls back without layout jumps over 4px.
