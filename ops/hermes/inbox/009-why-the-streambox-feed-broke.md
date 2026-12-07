# 009: Why the streambox feed broke on Dec 5

Goal: confirm why the church box's RTMP push to MediaMTX on the VPS kept breaking. Claude compared the app's recording
of the Dec 5, 2026 Saturday service (feed 8, media 79, 1:00:16) with the box's own SD-card file (1:09:16): the app copy
has 41 cuts of about 13 seconds, each a moment where the push stopped and the box connected again. The Nov 28 feed
(feed 5) has the same cuts. Both pushes ran at about 9.2 Mbps; the Dec 1 Bible study (0.5 Mbps) had none. The guess is
the path from the church to the VPS, not the VPS itself. This task finds out which side closed each connection and
how the path behaves.

This task **only reads and measures**. It restarts nothing, changes no setting and deletes nothing. Never print a
stream key: MediaMTX paths are `in/k<id>-<secret>`; print them as `in/k<id>-…`.

## Before you start
- Don't run step 4 while a broadcast is on air or a streambox feed is coming in (Home shows both). Steps 1 to 3 are
  fine at any time.

## Steps
1. **MediaMTX log for the two Saturdays.** `docker compose -p urpost-core logs --no-color --timestamps mediamtx` (or
   `docker logs --timestamps <the mediamtx container>`) for Dec 5, 2026 15:40 to 17:30 UTC and Nov 28, 2026 16:05 to
   17:10 UTC. Mask keys. Report: how many `is publishing to path` lines there are in each window; for every connection
   that ended, the reason MediaMTX gave (e.g. `EOF`, `connection reset by peer`, `i/o timeout`, `read timeout`,
   `terminated`) as a count per reason; and 10 sample lines around three of the breaks. If the log no longer reaches
   back that far, say so and report the oldest line's date.
2. **What the VPS was doing.** For the same Dec 5 window, give whatever history exists: `journalctl -k` lines (OOM
   kills, network errors), `sar -u -n DEV` if sysstat is installed, and `docker compose -p urpost-core logs core`
   lines mentioning `streambox`, `offload`, `restore`, `broadcast`. Say whether CPU or memory history exists at all.
3. **The church's address.** From the MediaMTX log, the IP address the box pushed from (it is the church's public
   address; write it only in the result, it is not a secret). Run `mtr -rwc 100 <that address>` (install nothing: if
   `mtr` is missing use `ping -c 100` and `traceroute`) and report loss and latency. Also report the VPS's own location
   as its provider shows it (`curl -s ipinfo.io/31.187.72.46` is fine) and `ethtool`/`ip -s link` error counters.
4. **The NAS loop (read only).** Since Dec 5 the same two services moved to the NAS and back every ~10 minutes (fixed
   in the PR that added this task). From the database (read-only copy), count `offload` and `restore` jobs per day
   since Dec 5 and their total bytes; and say whether the loop has stopped once that PR is deployed (the last
   `offload.queued` audit line for "Walking In The Realities Of The Spirit Part 6").
5. **MediaMTX's settings now.** `docker inspect` the mediamtx container: its `MTX_READTIMEOUT` (after this PR it
   should be `30s`) and image tag.

## Result
Write `ops/hermes/done/009-why-the-streambox-feed-broke.result.md` from the template, and push it to branch
`hermes/009`. End with one line: "Breaks were closed by: the box / MediaMTX (timeout) / the network (reset) / unknown".
