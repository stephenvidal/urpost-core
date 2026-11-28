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
