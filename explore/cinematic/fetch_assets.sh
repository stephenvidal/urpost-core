#!/bin/sh
# Downloads the assets the proof of concept needs (not committed): bundled-style fonts and the public-domain KJV.
set -e; D="${1:-assets}"; mkdir -p "$D/fonts" "$D/bible"
G=https://raw.githubusercontent.com/google/fonts/main/ofl
curl -fsSL -o "$D/fonts/BodoniModa.ttf"        "$G/bodonimoda/BodoniModa%5Bopsz%2Cwght%5D.ttf"
curl -fsSL -o "$D/fonts/BodoniModa-Italic.ttf" "$G/bodonimoda/BodoniModa-Italic%5Bopsz%2Cwght%5D.ttf"
curl -fsSL -o "$D/fonts/HankenGrotesk.ttf"     "$G/hankengrotesk/HankenGrotesk%5Bwght%5D.ttf"
curl -fsSL -o "$D/bible/kjv.json" https://raw.githubusercontent.com/thiagobodruk/bible/master/json/en_kjv.json
ln -sfn "$D/fonts" fonts
