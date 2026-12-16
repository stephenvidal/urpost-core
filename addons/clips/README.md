# Clips add-on

Cuts a clip post's moment out of its recording as a short video, ready to approve and post.

- **Takes:** job kind `clip`, queued when someone taps **Make the video** on a clip draft (Content).
- **Scopes:** `jobs.work`, `media.read`, `media.attach`, `drafts.create`. No approval: core has no such scope.
- **Does:** downloads the recording, cuts the moment, frames it (vertical 9:16, square, or landscape),
  burns in captions from the recording's transcript when asked (DejaVu Sans, white on a dark box), and
  attaches the video to the recording in the library. Core then gives the post a new draft revision that
  carries the video; a person approves it, and that exact video is what gets posted.
- **A newer cut** cancels the one still waiting or rendering; the old render stops and leaves no revision.
- **While a broadcast is on air or starts within 20 minutes** core hands out no clip work, and the
  container runs with low CPU shares, so a live push is never starved.

Run with core's `compose.yaml` (turned on in Add-ons › Included), or by hand:

    URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... python clips_addon.py

Needs `ffmpeg` (with libass) and `ffprobe`. The crop is the exact centre for now; panning and zooming the
crop window is the clip editor's job.

Vertical jobs accept a normalized horizontal pan (default 0.5) or the study motion treatment.
Study jobs use the source audio and transcript at the selected times. The broadcast name is optional.
Install the updated worker with core so it recognizes these fields. FFmpeg needs gradients, showwaves, drawtext and libass.
