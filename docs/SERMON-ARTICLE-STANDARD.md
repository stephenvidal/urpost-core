# R.O.R.E. standard for website posts from recorded services

Realms of Revelation Ecclesia, content framework **v1.1** (Oct 21, 2026). v1.0 was a full study article (eight sections,
1,200 to 2,000 words, a 12-point checklist). Stephen found it read like a thesis, so v1.1 is a **short curated post**:
the highlights of the message and quick things to remember, with the video. The editorial rules of v1.0 still apply in full.

A post is always a **draft, left pending**. Nothing is approved or published by the add-on; a person approves it in the app.

## The post (200 to 550 words, about a two-minute read)

| Section | What it is |
|---|---|
| Title, summary | Title under 70 characters; a 25 to 45 word summary for archive pages |
| Big idea | The message in 2 or 3 sentences |
| Remember this | 4 to 6 takeaways, in the order the message makes them: a short heading and one or two sentences. Up to 2 verified quotations. A Bible passage is named only if the speaker named it |
| Verse to remember | One verse, worded as the speaker read it aloud (optional) |
| This week | One question and one practical step (each optional) |
| Watch the full message | The YouTube video, and 3 to 6 timestamped chapters that jump into it |
| Continuing | One line when the speaker says the teaching carries on; no manufactured conclusion |

Metadata kept beside the text: service type (Bible Study, Praise & Worship, Special Service), speaker (only if the recording
names one), service date, main and supporting Scriptures, topics, chapters, review status (pending). Series and related
links are added only by a person when confirmed.

## Editorial rules (unchanged from v1.0)

1. Preserve doctrinal integrity; never substitute a more conventional interpretation.
2. Quotation marks only for words the speaker said, copied exactly. Everything else is explanation.
3. Never fabricate Scripture. Distinguish a speaker's paraphrase from verbatim Scripture.
4. Edit for readability, not reinterpretation.
5. Keep the speaker's ministry language (spiritual operation, the secret place, the realms of God, the deeper things of God).
6. Mark unclear names, incomplete statements, doubtful transcription and ambiguous references for a person; never guess.
7. If the teaching continues, do not manufacture a conclusion.
8. A person approves before anything is published.

## Before you approve (7 points, green before it reaches you)

The add-on does not hand over a flagged post. It checks the draft, sends the problems back to the AI, and has it rewrite (up to 3
times), keeping the best answer. Only a post that still has a problem after that arrives flagged, with the reason. The goal is
that the only things left for a person are the video link (automatic) and the approval.

1. It matches what was taught. *(every takeaway must point to words the speaker said, checked against the transcript)*
2. Bible references are right. *(the references exist, the speaker named the book, and the verse is worded as the speaker read it aloud)*
3. Quotes and quoted words were really said. *(checked by the add-on)*
4. Names and unclear spots are settled. *(the AI's flags and the add-on's findings are listed on top)*
5. Title, summary, speaker and date are right. *(the speaker comes from the recording, else Brand voice's "usually preaches"; the date is filled in from when the video was scheduled)*
6. The YouTube video is linked. *(automatic, see below)*
7. A person has approved it.

Each point is `Done` (a machine verified it), `Needs a look` (a problem was found, with the reason), `For you` or
`Waiting for the video`. Only point 7, the approval, is always for a person. A machine cannot judge doctrine: point 1 means every point is backed by real words, not that a person has agreed with the interpretation.

## Linking the video

The post is written when the recording is transcribed, but the YouTube video is scheduled afterwards, and the post is
approved a day or so after that. So the text keeps two placeholders (`{{video}}`, `{{t:SECONDS}}`) and core fills them in
later (`videolink.py`, every minute):

- It looks for a **public or unlisted** YouTube video made from the post's recording: the live event on a scheduled
  broadcast (it exists as soon as the broadcast is set up, before it airs), or else an uploaded video.
- It then adds the **next revision** with the address and chapter links (`&t=…s`). That revision is a draft like any other
  and needs approval; the first revision is never changed.
- It leaves a post alone once a person has **edited or approved** it (their text stays theirs), and never links a private video.
- A WordPress page turns a YouTube address alone on its line into the embedded player.

## How urPost Core applies it

The AI drafts add-on writes the post after the video and clip drafts (`part: "article"`). If it cannot, the other drafts stand
and the job result says why. A message under 1,500 words (after the brand voice's "opening to leave out") is held, not padded.
Code checks quotes (word for word, 2 at most), chapter times, Scripture references (book and chapter exist, book named in the
recording; speech recognition spellings such as "roman's" count), and any words in single quotation marks that the speaker
never said. The speaker, date and series are never invented; the AI's own flags are listed first under "Before you approve".
