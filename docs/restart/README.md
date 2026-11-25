# urPost Studio restart

Approved by Stephen on Nov 25, 2026. This folder holds the reference for the rebuild of core's web app.

- `PLAN.md`: the product and UX plan, exported from the live doc (https://claude.ai/artifact/QU8wBTHnQNrk2cK4gBUyA2). The live doc is the source of truth; re-export it when it changes. The "Development plan" section has the milestones (M1 to M7) and the first tasks.
- `prototype.html`: the approved clickable prototype (version 7), a single file with sample data. Open it in a browser. Nothing is sent anywhere.
- `prototype-src/`: the prototype's parts. `python3 build.py` rebuilds `prototype.html`.

The prototype is a design reference, not production code: the real screens are written in `web/` (React, TypeScript) against core's API and rules (see CLAUDE.md).
