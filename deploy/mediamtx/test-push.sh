#!/bin/sh
# Pushes a test pattern with a tone to the streambox receiver, the way the church box would.
# Usage: test-push.sh rtmp://your-server:1935/in k5-0123abcd... [seconds]
set -e
[ $# -ge 2 ] || { echo "usage: $0 <server address> <stream key> [seconds]"; exit 2; }
exec ffmpeg -hide_banner -re -f lavfi -i "testsrc2=size=1280x720:rate=30" -f lavfi -i "sine=frequency=440:sample_rate=48000" \
  -c:v libx264 -preset veryfast -pix_fmt yuv420p -g 60 -b:v 2500k -c:a aac -b:a 128k -t "${3:-60}" -f flv "$1/$2"
