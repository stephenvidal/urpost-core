# Phase 1: the new app layout (Dec 7, 2026)

Web only. No server or schema change, and nothing about how a service airs changes. Built from the approved review
("urPost: honest review and the road to SaaS") and the clickable mockup Stephen approved on Dec 7, including its map
of old pages to new ones.

## Five spaces

| Space | What it holds now |
|---|---|
| **Home** | The approvals inbox. One **Needs you** list: every approval (opens the exact revision), "not ready to air" for the next service, held or failed sends, channels whose login stopped or ends soon, streambox recordings waiting for a date, a missed feed. The next-service hero shows its readiness as ticks and opens the service. Then Going out this week, Reach of the last service, Health (everything working, or what isn't), Recently sent. |
| **Services** | Tabs Upcoming (with the streambox card), Past, Calendar, Schedules. A live service opens its own page instead of a sheet. |
| **A service** (new page) | Tabs **Overview** (ready to air with one-tap fixes, when it airs, approval, history, archive), **What airs** (recording, intro and closing, blackouts, cinematic version), **Words and thumbnail**, **Go live** (channels, change date or channels, Plan B, pre-flight checks, the control room link while on air, the receipt), **After** (transcript, posts from this service, Make posts, reach). |
| **Posts** | Tabs Board and List. Posts still open in their sheet; a service opens its page. |
| **Studio** | Tabs Thumbnails, Templates, Files, Brand kit, **Brand voice** (moved from Settings). |
| **Settings** | 13 entries instead of 21 (below). |

## Settings

- Your account
- Church: Church details, Team, Appearance
- Connections: Channels and website player, Streambox, Alerts
- Services: **Service presets** (tabs Schedules, Intro and closing, Blackouts, Cinematic study)
- AI: **AI providers** (tabs Writing = the Ask urPost key every feature falls back to, Pictures)
- System: **Storage and health** (tabs Status and limits, Storage, Backups, Ready to go live), Add-ons, Shared links, Recently removed

Old addresses still work: `go('limits')`, a remembered page, an alert link or a Get set up step lands on the page and
tab that holds it now (`MOVED` in `App.tsx`). `?entry=<id>` of a live service opens that service's page.

Not in Phase 1 (needs the Service model, Phase 2): named presets per schedule (intro, blackout look and cinematic per
preset), one approval rule across What airs, the What airs timeline editor, plans and campaigns tab in Posts, Studio
clip editor and AI templates.

## One component set

`ui.tsx`: `PageHead`, `Tabs`, `Card` (`pad` or `flush`), `Line`, `Sheet`, `Embedded` (a page shown inside another
page's tab keeps only its lede and actions). `styles.css` ends with the rules that make the same role the same size:
controls 2.75rem (44 px at 100%) or 2.25rem (36 px), cards 18 px padding, tabs one style, sheets never taller than the
screen with the head kept in view, the phone bar always pinned.

Checks:
- `python web/tests/check_styles.py`: no inline padding, height, font or font size on screens.
- `python web/tests/test_ui_audit.py [shots]`: a real core server seeded with a believable church
  (`web/tests/seed_server.py`), every page, tab and the common sheets, at 390 and 1280 wide, light and dark, 100% and
  140% text, in 4 browsers at once. Fails on sideways scroll (naming the element), an unpinned phone bar, a control of
  another height or with its label cut, a card of another padding, a sheet off the screen or not scrolling inside.
  `AUDIT_QUICK=1` (or `=140`) runs one pass at phone width.

## What to check in production

1. Home: Needs you lists the next service's missing pieces first, then approvals; tapping an approval opens Review on that exact revision.
2. Services › Upcoming: tapping a live service opens its page; the five tabs all load; Go live › Change date or channels opens the entry sheet.
3. A service › What airs shows the same Recording, Intro and closing, Blackouts and Cinematic panels as the old sheet.
4. Settings: 13 entries; Service presets, AI providers and Storage and health each show their tabs; Brand voice is under Studio.
5. An old alert link (`/?entry=<id>`) for a live service opens that service.
6. On a phone, scroll to the bottom of any page: the bar stays at the bottom; open any sheet: its close button stays in view.
