# Transcripts add-on

Makes a transcript (`transcript.json`) and captions (`captions.vtt`, `captions.srt`) for each recording and attaches them to it in the library.

It runs beside core in `compose.yaml` (service `transcripts`): Add-ons › Included › Transcripts › **Turn on**. Core writes the add-on's key straight into the add-on's own volume; nobody copies a key. Every recording uploaded from then on is transcribed automatically; the Library's recording sheet has a Transcribe button for older ones.

On the one-CPU VPS it runs at low CPU priority (`cpu_shares: 128`), and core hands it no new work while a broadcast is on air or starts within 20 minutes.

Elsewhere (a GPU machine, say): Add-ons › Add with name "Transcripts", kind of work `transcribe`, permissions Take jobs, Read library files, Add files it makes. Copy the key, then `docker build -t urpost-transcripts addons/transcripts && docker run -d --restart unless-stopped -e URPOST_URL=https://your-urpost -e URPOST_ADDON_TOKEN=upa_... -v whisper-models:/root/.cache urpost-transcripts`.

`URPOST_WHISPER_MODEL` picks the model (`small` by default; `medium` or `large-v3` are better and need more memory or a GPU). `URPOST_WHISPER_THREADS` limits CPU threads (0 = all).

Long recordings are heard in pieces: the video is first reduced to 16 kHz mono audio with ffmpeg, then anything longer than `URPOST_WHISPER_CHUNK_S` (300 seconds by default) is transcribed five minutes at a time, each piece heard 15 seconds past its end so no sentence is cut, and the pieces are joined in recording time. This keeps memory under about 1 GB with the `small` model whatever the length (a 78-minute file read whole needed over 4 GB). `URPOST_WORKER_NAME` labels this computer in the app (default: the host name).
