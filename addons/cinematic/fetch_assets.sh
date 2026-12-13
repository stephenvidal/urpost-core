#!/bin/sh
# Downloads what the cinematic add-on draws with (not committed): the fonts (SIL Open Font License, from Google Fonts'
# repository) and the King James Version (public domain). Run once at image build: sh fetch_assets.sh /app/assets
set -e
D="${1:-assets}"
mkdir -p "$D/fonts" "$D/bible"
G=https://raw.githubusercontent.com/google/fonts/main/ofl
get() { curl -fsSL --retry 4 --retry-all-errors -o "$1" "$2"; }
get "$D/fonts/NotoSerif.ttf"          "$G/notoserif/NotoSerif%5Bwdth%2Cwght%5D.ttf"
get "$D/fonts/NotoSerif-Italic.ttf"   "$G/notoserif/NotoSerif-Italic%5Bwdth%2Cwght%5D.ttf"
get "$D/fonts/Inter.ttf"              "$G/inter/Inter%5Bopsz%2Cwght%5D.ttf"
get "$D/fonts/BodoniModa.ttf"         "$G/bodonimoda/BodoniModa%5Bopsz%2Cwght%5D.ttf"
get "$D/fonts/BodoniModa-Italic.ttf"  "$G/bodonimoda/BodoniModa-Italic%5Bopsz%2Cwght%5D.ttf"
get "$D/fonts/HankenGrotesk.ttf"      "$G/hankengrotesk/HankenGrotesk%5Bwght%5D.ttf"
get "$D/bible/kjv.json" https://raw.githubusercontent.com/thiagobodruk/bible/master/json/en_kjv.json
