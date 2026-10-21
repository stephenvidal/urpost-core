# NAS add-on

Moves recordings that have aired off the server and onto a NAS folder, and brings them back when they are wanted
again. Core decides; this program only copies and checks.

**What leaves, and when.** A recording leaves 7 days after its broadcast ended (`URPOST_OFFLOAD_DAYS` on core), and
only if it actually aired. It never leaves while it is tagged **Keep** (Library › the recording › Storage), is scheduled,
is tagged for a weekly service, or has a broadcast that hasn't finished. Transcripts, clips, pictures and everything
else stay on the server. One recording moves at a time, and nothing moves while a broadcast is on air or about to start.

**Moving now.** Library › the recording › Storage › Move to the NAS now skips the wait (and works on a recording that never aired), for when space runs short. Keep, scheduled use, a weekly-service tag and an unfinished broadcast still keep it here.

**How it is made safe.** The add-on downloads the file into the NAS folder, reads the copy back and hashes it, and
tells core. Core hashes its own file again and deletes it only if the two match and the file is still free to go. Any
mismatch leaves the file where it was, the job fails with the reason (and an alert), and that recording is not tried
again for a day. The add-on never deletes anything on the NAS.

**Coming back.** Scheduling something that uses a recording on the NAS is refused with "being brought back"
and starts the return by itself; a weekly service does the same for its tagged recording. A person can also press
Bring it back. The file is checked against its recorded checksum before it is put in place. The NAS copy stays.

## Run it

It runs wherever the NAS is reachable (the church computer, a Raspberry Pi, the NAS itself), and only makes outgoing
HTTPS calls to core. In core: **Add-ons › Add**, work `offload` and `restore`, permissions: take jobs, read library
files, and move files to and from the NAS. Save the key, then:

    URPOST_URL=https://urpost-core.nsystems.live URPOST_ADDON_TOKEN=upa_... URPOST_NAS_DIR=/path/to/share python nas_addon.py

or with the church-computer Compose file: put the key in `keys/nas/token`, set `URPOST_NAS_PATH` in `.env`, and
`docker compose --profile nas up -d`. It needs free space on the NAS for the recording plus 2 GB.
