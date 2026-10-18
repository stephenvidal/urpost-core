# AI drafts add-on

When a recording's transcript is ready, this writes drafts for a person to approve: the full video's title and description (with other title ideas beside it) and a caption for each of 3 to 5 clip moments, with the moment's times and the words said. It never approves anything.

It runs beside core in `compose.yaml` (service `drafts`). To use it:
1. Add-ons › Included › AI drafts › **Turn on**. Core writes the add-on's key straight into the add-on's own volume; nobody copies a key.
2. **Set up the AI**: choose Anthropic (Claude), OpenAI or an OpenAI-compatible server, a model, and paste the provider's API key. The key is sealed in core, never shown again, and only this add-on reads it back.
3. Every transcript that finishes from then on gets drafts. A recording's sheet in the Library has **Write drafts** for older ones.

Checks made in code after the AI answers: titles over 100 characters are dropped, clips must be 10 to 90 seconds inside the recording, and a clip's quote must really be in the transcript around those times (otherwise the clip is left out and the video draft carries a note saying so).

Elsewhere (not from core's Compose file): give its key the scopes Take jobs, Read library files and Write drafts and the kind `draft`, then `docker run -e URPOST_URL=https://your-urpost -e URPOST_ADDON_TOKEN=upa_... urpost-drafts`. It reads its AI settings from core either way.
