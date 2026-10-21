# R.O.R.E. standard for website articles from recorded services

Realms of Revelation Ecclesia, content framework v1.0 (Stephen Vidal, Oct 21, 2026). This is the standard the AI drafts
add-on writes to (`addons/drafts/article.py`) and the standard a person reviews against. An article is always a
**draft, left pending**. Nothing is approved or published by the add-on; a person approves it in the app.

It combines four approaches: **Sermon Recap** (the central message, clearly), **Bible Study** (the Scriptures and
teaching set out in order), **Teaching Highlights** (revelations, distinctive insights, memorable statements) and
**Sermon Companion** (the video, timestamped chapters, related teachings). The result must give real spiritual instruction
to a reader who never watches the recording, and still draw them to it.

The church's blog should feel like a curated library of teachings, not a pile of automated transcripts. Not an academic
paper, not an over-simplified devotional, not a chronological transcript.

## 1. The reader-facing template

Headings are illustrative. Each post uses natural, topic-specific headings, not the same labels every time.

| # | Section | Size | What it does |
|---|---|---|---|
| | Header | | Title, "Speaker · service date · read time", primary and supporting Scriptures, category tags |
| 1 | Opening reflection | 100–150 words | Begins with the central question, tension or challenge; invites the reader in without giving every conclusion away |
| 2 | The message at a glance | 120–180 words | Primary argument, central Scripture, spiritual direction; a one-line "central message" |
| 3 | Scripture foundation | 150–250 words | The primary text (KJV excerpt) and how the speaker uses it; supporting passages; Scripture clearly separated from the speaker's interpretation |
| 4 | The teaching unfolded | 500–900 words | 3 to 5 themes, not minute by minute |
| 5 | Key revelations and teaching highlights | 3–5 highlights, 200–300 words | Takeaway, short context, optional verified quote with its recording timestamp |
| 6 | Reflection and spiritual application | 150–250 words | 3 to 5 questions that follow from the teaching, and one practical challenge |
| 7 | Watch the full teaching | | The embedded recording; 4 to 8 timestamped chapters linked to it |
| 8 | Continue your study | optional | Next installment (only once published), related teachings, a ministry contact invitation |

## 2. Content specifications

| Component | Requirement |
|---|---|
| Article length | 1,200–2,000 words, flexible |
| Teaching sections | 3–5, from the actual content |
| Scripture references | All substantive passages used |
| Teaching highlights | 3–5, no repetition |
| Reflection questions | 3–5 |
| Verified direct quotations | 0–3, when particularly valuable |
| Video chapters | 4–8 meaningful timestamps |
| Excerpt | 30–50 words |
| Featured image | 16:9, consistent ministry branding |
| Reading level | Accessible to general adult readers |
| Perspective | Third-person editorial, faithful to the speaker |
| Status | Draft → Review → Approved → Published |

Word counts are targets, not quotas. A short service is not padded and a complex teaching is not oversimplified to fit.

## 3. Editorial rules (manual or AI)

1. **Preserve doctrinal integrity.** Keep the speaker's positions, terms and meaning. Never swap in a more conventional interpretation because a teaching is unfamiliar.
2. **Quotations versus paraphrase.** Direct quotations match the recording; summaries are explanations, never in quotation marks or attributed as exact words.
3. **Verify Scripture.** Confirm book, chapter, verse and translation. Never fabricate a reference. Distinguish a speaker's paraphrase from verbatim Scripture.
4. **Edit for readability, not reinterpretation.** Remove transcription artifacts, fillers, redundancy, interruptions. Keep repetition that serves the teaching.
5. **Respect the speaker's voice.** Keep terms such as spiritual operation, the secret place, the realms of God, the deeper things of God. Clarify by context, not replacement.
6. **Handle uncertain content carefully.** Mark unclear names, incomplete statements, doubtful transcription and ambiguous references for a person. Never guess missing words or silently reconstruct them.
7. **Respect teaching continuity.** Recognise multi-part lessons. Do not manufacture a conclusion when the speaker means to continue.
8. **Require editorial approval** for doctrinal accuracy, context, Scripture, quotations and readiness.

## 4. Adaptive logic

Required sections: opening reflection, message at a glance, Scripture foundation, teaching unfolded, highlights, reflection and application.
Conditional: video and chapters (when the recording URL is known), direct quotations (only if verified), series navigation (only if confirmed), closing prayer (only if the service supports it), related teachings (only real, relevant, published content).
"Required" means the process must evaluate and address the section, not invent material to fill it. **If the source is too thin, the article is held for review.**

## 5. WordPress structure

Content is separate from metadata. Metadata: post title, 30–50 word excerpt, service type (Bible Study, Praise & Worship, Special Service), speaker (verified), service date, primary and supporting Scriptures, series name and installment (when confirmed), recording URL, chapters (timestamp and title), topics, review status (pending, approved, needs clarification). Ordinary posts, categories, tags and custom fields to start; a custom post type later if the library grows.

## 6. Workflow

1. Transcript intake (the unmodified source is kept). 2. Content analysis. 3. Article composition. 4. Source verification (quotations, Scripture, timestamps, attribution, sensitive doctrinal or prophetic statements). 5. Editorial quality review. 6. WordPress draft preparation. 7. Human approval and publication.

## 7. Publication checklist (12 points)

1. The central message accurately reflects the original teaching.
2. All scriptural references have been verified.
3. No unsupported theological claims have been introduced.
4. Direct quotations and speaker attributions are accurate.
5. The article reads naturally as a standalone teaching.
6. Teaching highlights add value without duplicating the main body.
7. Reflection questions follow from the original message.
8. Video timestamps correspond to the correct segments.
9. Series information and related links are accurate.
10. The article contains no unresolved transcription ambiguities.
11. The title, excerpt and metadata are publication-ready.
12. A human editor has approved the final version.

## 8. Final direction

Enough substance to teach independently; a library, not a transcript archive. For a multi-part study, about 1,500–1,800 words with four or five major teaching sections, several verified highlights, supporting Scriptures and the embedded recording, and a conclusion that acknowledges the teaching continues rather than suggesting the subject is finished.

---

## How urPost Core applies it

The AI drafts add-on makes one article draft per recording, after the video and clip drafts (`part: "article"` in the draft's `data.ai`). If the article cannot be written the other drafts stand, and the job result says why (`article: "not written: …"`).

- **Held, not padded.** A message under 1,500 words (about ten minutes of speech, after the brand voice's "opening to leave out") gets no article; the job result says `held: …`.
- **Code checks what a machine can check.** Quotations must appear word for word in the transcript (the timestamp comes from where they were found, not from the AI); at most 3 are kept. Chapter and highlight times must be inside the recording, after the opening, 60 s apart. Scripture references are parsed against the 66 books and their chapter counts, and the book must be named in the recording; a supporting reference that fails is dropped from the metadata and reported. Sizes (article, teaching sections, highlights, questions, excerpt, chapters) are measured against section 2.
- **The checklist is honest.** Each of the 12 points is `pass` (a machine verified it), `flag` (a problem was found, with the reason) or `person` (needs a human). Points 1, 3, 7, 9 and 12 are always `person`; nothing can mark the last one done except a person approving the draft. The AI's own `review_flags` (unclear names, doubtful transcription, sensitive statements) and the code's findings are listed under "To review before approving" in the Content screen.
- **Speaker, date, series and recording link are never invented.** The speaker is filled only if the recording names one. The service date and recording URL come from the job's payload (`service_date`, `recording_url`); without them they are flagged, and chapters are listed without links.
- **Scripture wording** (the KJV excerpt) comes from the model, so it is always flagged for a person to check against a Bible.
- Brand voice and the service structure apply as for the other drafts. The article is written from the message only (never the opening); a closing call belongs only in the closing reflection.
