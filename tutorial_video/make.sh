#!/usr/bin/env bash
# bash make.sh WORKDIR: render every frame in 4 parallel parts and join them with the narration.
# WORKDIR needs pass (the passcode), textbook/ (page pictures), and voice.wav + timing.json from voice.py.
# To update the public copy, copy the finished video to docs/demo/class-prep-tutorial.mp4.
set -euo pipefail
W=$(realpath "$1"); cd "$(dirname "$0")"
N=$(python3 -c "import json,sys;print(round(json.load(open(sys.argv[1]))[-1]['end']*30))" "$W/timing.json")
rm -rf "$W/frames"
pids=(); for k in 0 1 2 3; do node render.js "$W" --from $((N*k/4)) --to $((N*(k+1)/4)) & pids+=($!); done
for p in "${pids[@]}"; do wait "$p"; done
[ "$(ls "$W/frames" | wc -l)" = "$N" ] || { echo "Some frames are missing"; exit 1; }
ffmpeg -v error -y -framerate 30 -i "$W/frames/%05d.jpg" -i "$W/voice.wav" -af "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000" \
  -c:v libx264 -preset medium -crf 19 -pix_fmt yuv420p -c:a aac -b:a 160k -movflags +faststart -shortest "$W/class-prep-tutorial.mp4"
