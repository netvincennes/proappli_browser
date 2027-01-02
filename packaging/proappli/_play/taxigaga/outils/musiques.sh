#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Prépare un morceau : sh outils/musiques.sh FICHIER.mp3 malik-1  ->  musiques/malik-1.ogg et .mp3, au même volume pour tous.
set -e
cd "$(dirname "$0")/.."; mkdir -p musiques; W=$(mktemp --suffix=.wav)
gst-launch-1.0 -q filesrc location="$1" ! decodebin ! audioconvert ! audioresample ! audio/x-raw,format=S16LE,rate=48000,channels=2 ! wavenc ! filesink location="$W"
V=$(python3 -I - "$W" <<'P'
import sys,wave,audioop
w=wave.open(sys.argv[1]); b=w.readframes(w.getnframes()); r=audioop.rms(b,2)/32768; p=audioop.max(b,2)/32768
print(round(min(.14/r,.97/p),3))
P
)
for f in "ogg:opusenc bitrate=88000 ! oggmux" "mp3:lamemp3enc target=bitrate cbr=true bitrate=112 ! id3v2mux"; do
  gst-launch-1.0 -q filesrc location="$W" ! wavparse ! audioconvert ! volume volume="$V" ! audioconvert ! ${f#*:} ! filesink location="musiques/$2.${f%%:*}"
done
rm -f "$W"; ls -l musiques/"$2".*
