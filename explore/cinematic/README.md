# Cinematic Bible study (exploration, not for main)

Branch `claude/explore-cinematic-study`. Idea: urPost airs a recording a week later, so the audio and transcript exist
before air time. Re-render the faceless study as a calm motion-graphics video: same audio, scripture shown while it is
read, chapter tags, an opening title, brand/season colours from `docs/STYLE-GUIDE.md`.

## Try it
```
./fetch_assets.sh assets                       # fonts + public-domain KJV (not committed)
python3 make_standin.py out/                   # espeak stand-in recording + transcript.json (no real recording needed)
python3 build_plan.py out/transcript.json assets/bible/kjv.json '{"season":"advent","eyebrow":"Wednesday Bible Study","title":"The Word Made Flesh","subtitle":"John 1","org":"Your Church","topics":[{"t":8.5,"title":"In the beginning"}]}' > plan.json
python3 render.py plan.json out/service.m4a sample.mp4 --workers 4      # add --still 12 30 for PNG frames
```
`pip install numpy pillow`; ffmpeg needed. Output is H.264/AAC, the only video codec Facebook live takes.

## What is here
- `scripture.py` finds spoken references in `transcript.json` ("John chapter one verses one through five", "Psalm one hundred nineteen verse one hundred five", "John 8:12") and checks each against real chapter/verse counts, so mishearings that aren't a verse are ignored.
- `bible.py` loads the King James text (public domain). `plan.json` is the whole interface between transcript and renderer.
- `render.py` draws frames from time alone (numpy + Pillow), encodes pieces in parallel, joins and muxes the original audio.

## Measured here (4 vCPU sandbox, 1280x720, 30 fps)
46 s sample: 28.6 s to render with 4 workers = 1.6x real time (48 frames/s total, about 12 per core).
Extrapolated, not measured on a long file: a 60 min study is about 38 min on 4 cores, about 2.5 h on one.

## Honest limits
- The real Sunday/Bible study recording was not available (YouTube is blocked from this environment), so audio is a robotic stand-in and timings are not from faster-whisper.
- Today's transcripts have segment timings only (`transcripts_addon.py` writes start/end/text). The detector spreads words across the segment (about 1 s error). One line, `word_timestamps=True`, in the add-on gives real word times.
- Verses appear when the reference is named and fill in at a reading pace; they are not aligned to the speaker actually reading. Aligning transcript words to the verse text is the next accuracy step.
- Five verses in one card is a wall of text; long passages should page (2-3 verses per card).
- Topic tags are supplied by hand here; the AI drafts add-on could propose them.
- No audio-reactive behaviour beyond the middle glow breathing with voice level.

## Deterministic pipeline (`pipeline.py`)
```
python3 pipeline.py recording.(mp4|ts|m4a) work/ --meta '{...title, subtitle, eyebrow, org...}' [--transcript transcript.json] [--theme theme.json]
```
1. **Audio**: ffmpeg extracts fixed 44.1 kHz stereo from whatever is given. For a live push this is the MPEG-TS that the streambox ingest already files as a library recording; for an upload it is the file itself.
2. **Transcript**: the add-on's `transcript.json` if present (preferred, so nothing is transcribed twice), else faster-whisper with word timestamps.
3. **Plan** (pure function): scripture moments, chapter tags chosen by rule (each new book/chapter, 90 s apart), title/speaker from the schedule, theme. Written as sorted-key JSON.
4. **Render**: frames depend only on time and plan; x264 with fixed settings.
5. **manifest.json**: sha256 of recording, transcript, Bible file and plan, plus the code version.

Verified here: two runs from the same inputs gave the same plan hash and identical decoded frames (`ffmpeg -f framemd5` compared). No step takes a human edit; the only inputs are the recording, the schedule's words and the theme file.

Fit with urPost (not built): an add-on kind `cinematic` (scopes `jobs.work`, `media.read`, `media.attach`) that runs this on the church PC, attaches `cinematic.mp4` under the recording, and is queued from the recording's sheet or a post-plan line. Core would check H.264/AAC (already required for Facebook live) and use the file as the library recording to schedule live.

## Church look (`--theme theme.json`)
`{"hero": "#hex", "brand": "#hex", "bg": "#hex", "ink": "#hex"}` overrides the season palette; fonts and logo are the next fields. rorecclesia.com could not be read from this environment (blocked), so the PoC uses the urPost style-guide palette until the church's colours, fonts and logo are supplied.

## RORE look (from Stephen's phone screenshots of rorecclesia.com, Nov 27)
`theme_rore.json` + `meta_rore.json`: navy `#224A66` over `#101F31`, gold `#D4A540`, cream `#FFF9EC`, Noto Serif titles with the second line in gold italic (as the site's "Encounter God. / Find your place."), Inter body, wide-tracked gold eyebrows, the lion crest top right. Colours were eyeballed from screenshots; fonts are my best match (Noto Serif / Inter), not confirmed. `assets/logo/crest_standin.png` is cropped from a screenshot and is low resolution; the real logo file should replace it.

## First real audio (Stephen's 87 s intro clip, Nov 28)
`intro_transcript.json` (his typed transcript, segment starts only) + his MP3 -> `meta_intro.json` -> `pipeline.py`. Rules added:
- **`quotes.py`**: a verse quoted without its name is found by word-trigram match against the KJV. "God did not give us the spirit of faith and of love and of a sound mind" -> 2 Timothy 1:7, shown as the real KJV text with its reference.
- **Key lines**: segments of 2 to 9 words ending in . ! ? become a large centred card ("Satan attacks our identity.", "Continue to sow.").
- **Quiet captions** for everything else (sentence-aware, 12 words max a line) so the screen is never only a background.
- **`misheard`** fixes from the brand voice applied first ("Trabaphire" -> "Tribe of Fire").
Render: 87 s in about 48 s on 4 cores (1.8x real time). Not verified: the audio was never transcribed by Whisper here, so word timing is Stephen's whole-second stamps.

## v2 look (`render2.py`, plan `"style": "v2"`, `meta_intro_v2.json`)
Taken from rorecclesia.com's own language: an inset gold frame with corner ticks that draws itself in, whose bottom edge fills with gold as the study plays (the site's gold-framed photo); a broadcast bug (tracked gold caps top left, crest top right); a speaker lower third (navy panel, gold bar, serif name, tracked role); parts as gold serif numerals ("01", like the site's service cards); key lines set word by word with the last words in gold italic (like "Encounter God. / Find your place."); scripture as the site's blockquote (gold bar, large quote mark, cream italic, "2 TIMOTHY 1:7 · KJV"); captions in a quiet lower-third band; light falling from above; a breathing "Tribe of Fire" emblem for silences of 5 s or more; an outro with the crest, website and service times. All placed by rule. 1.5x real time on 4 cores at 720p.
Speaker name, outro times and website come from the plan (in urPost: the schedule and Church details); "Bishop Marlon Curtis" is taken from the website, not confirmed as this clip's speaker.

## EffectCraft / FilmCraft (storytold, read Nov 28, not run)
Both are open source (MIT/Apache), pure Rust, alpha (EffectCraft's first commit 1 Oct 2026; its README says not yet for production client work).
- **EffectCraft** (After Effects-like compositor): `.ecproj` is versioned JSON; `effectcraft-cli` renders headless (`render --comp C --out f.mp4 --format h264`), sets properties (`set`), runs AE-style JavaScript (`script`, `run_script` over MCP), has Glow, CC Light Rays, Lens Flare, Add Grain, Fractal Noise among 308 effects, H.264/AAC with its own encoders, CPU or `--gpu`. Fit: a person designs the Bible-study template once in the app (layers named `verse`, `ref`, `keyline`, `lowerthird`...); the pipeline copies it, fills the text and in/out times from `plan.json` with a script, renders headless, and core muxes the audio. Same template + plan + pinned version = repeatable.
- **FilmCraft** (NLE): useful later for loudness/ducking or captions, not needed for this render.
- Unknowns: render speed for a 60-min comp on the church PC, Linux stability, behaviour of a version upgrade on an old template. The build here was blocked by this sandbox's safety check (compiling and running third-party code), so nothing was measured.

## Timing (Nov 28): why text came early or left early, and the fix
The two real-audio videos used Stephen's typed transcript: whole-second segment starts and no word times, so each line's end, and where a long line splits, were estimates. Fix, now in the code:
- The transcripts add-on writes word times (`word_timestamps=True`, `segments[].words[]`), only on this branch.
- `build_plan.py` uses them when present: a caption, key line or quoted verse appears 0.12 s before its first word and stays until 0.35 s after its last; captions hand over one at a time and a line never leaves before its last word.
- `pipeline.sync_check` checks every on-screen item against its words; `--require-words` refuses to render when anything would show early (more than 0.35 s), leave early, or has no word times. The typed transcript fails it (13 items unchecked), as it should.
Not yet done: running Whisper on the real audio (model downloads are blocked from this environment), so the fix is tested only with a fabricated word-timed transcript.

## Real word timing (Nov 28, Hugging Face allowed)
`whisper_words.py` (faster-whisper small, CPU int8: 12 s for the 87 s clip, including load) gives word times; `align.py` keeps Stephen's corrected words and takes the times from the audio (difflib; misheard "Same" takes the time of "Satan"); 107 of 107 words placed. The typed stamps were up to 13.7 s off (2 Timothy 1:7: typed 0:54, spoken 67.8 s). With `--require-words` the sync check passes with 0 problems and 0 unchecked, and key-line words now appear on the exact word that is spoken (`word_t`).
Lesson for the add-on: decode with ffmpeg and pass samples to faster-whisper; PyAV's `metadata_errors` mismatch broke it here too.

## Editorial pass (Nov 28): show what matters, not a transcript
`editorial.py`: the AI reads the word-timed transcript and returns only quotes copied from it (parts, key lines, study notes, scriptures); it never writes times or positions. Code finds each quote in the timed words, checks it (verbatim, length, real verse) and places it by rule: centre stage holds one thing at a time, scripture beats a key line, two centre items' spoken spans are at least 1 s apart; notes build up on a right-hand rail (max 4 shown, newest bright); parts lower left; no verbatim captions. Dropped picks are listed in the plan. The AI answer is stored in the plan so re-renders repeat exactly. `editorial_intro.json` was written by Claude in the thread with this prompt (the connected Ollama key failed here); in urPost the add-on would call the church's own AI key (Settings). Also new in v2: a quiet "voice line" (20 mirrored log-frequency bands, gold, low, dims when a card is up) and quoted verses that fill in across the time they are spoken. Sync check: 0 problems, 0 unchecked.

## Editorial pass (Nov 28): show what matters, not a transcript
`editorial.py`: the AI reads the word-timed transcript and returns only quotes copied from it (parts, key lines, study notes, scriptures); it never writes times or positions. Code finds each quote in the timed words, checks it (verbatim, length, real verse) and places it by rule: centre stage holds one thing at a time, scripture beats a key line, two centre items' spoken spans are at least 1 s apart; notes build up on a right-hand rail (max 4 shown, newest bright); parts lower left; no verbatim captions. Dropped picks are listed in the plan. The AI answer is stored in the plan so re-renders repeat exactly. `editorial_intro.json` was written by Claude in the thread with this prompt (the connected Ollama key failed here); in urPost the add-on would call the church's own AI key (Settings). Also new in v2: a quiet "voice line" (20 mirrored log-frequency bands, gold, low, dims when a card is up) and quoted verses that fill in across the time they are spoken. Sync check: 0 problems, 0 unchecked.
