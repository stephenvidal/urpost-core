# Transcripts add-on

Makes a transcript (`transcript.json`) and captions (`captions.vtt`, `captions.srt`) for each recording and attaches them to it in the library.

1. In urPost, Add-ons › Add: name "Transcripts", kind of work `transcribe`, permissions Take jobs, Read library files, Add files it makes. Copy the key.
2. Run it: `docker build -t urpost-transcripts addons/transcripts && docker run -d --restart unless-stopped -e URPOST_URL=https://your-urpost -e URPOST_ADDON_TOKEN=upa_... -v whisper-models:/root/.cache urpost-transcripts`
3. Every recording uploaded from then on is transcribed automatically; the Library's recording sheet has a Transcribe button for older ones.

`URPOST_WHISPER_MODEL` picks the model (`small` by default; `medium` or `large-v3` are better and need more memory or a GPU).
