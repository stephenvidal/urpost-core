# Cinematic Bible study add-on

Re-makes a recorded study as a calm motion-graphics video: the teacher's own voice, each scripture on screen the moment it is read, key lines and study notes picked by the church's AI, part titles, the brand kit colours. It never approves anything: the video comes back as a draft revision of the service for an Admin to approve.

- Kind `cinematic`; scopes `jobs.work`, `media.read`, `media.attach`, `drafts.create`.
- Included in `compose.yaml` (turn it on in Settings › Add-ons). It reads the AI drafts key; without one, only the scripture it hears named or quoted is shown.
- Needs a transcript with word timings (the Transcripts add-on writes them since Nov 29, 2026). Core asks for one first when needed.
- `URPOST_CINEMATIC_WORKERS` (default: all CPUs; compose sets 1 on the VPS) renders 10-second pieces in parallel. About 1.3× real time on 4 cores at 720p.
- `URPOST_CINEMATIC_ASSETS`: where `fetch_assets.sh` put the fonts and the KJV.

Run by hand on another computer:

```sh
sh fetch_assets.sh assets
pip install httpx anthropic numpy pillow
URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... python cinematic_addon.py
```
(with `../drafts` beside it, as in this repository). The pipeline can also run on its own: `python engine/pipeline.py recording.mp3 out --meta '{"style":"v2","eyebrow":"Bible study","title":"Faith and","title_accent":"Identity","subtitle":" ","org":"Church"}' --transcript transcript.json`.
