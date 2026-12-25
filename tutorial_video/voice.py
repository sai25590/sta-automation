"""Narrate script.json with the Kokoro voice model: writes voice.wav and timing.json to the work folder.

python voice.py WORKDIR   (needs kokoro-onnx, soundfile and WORKDIR/kokoro/{model.onnx,af_heart.bin})
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

work, here = Path(sys.argv[1]), Path(__file__).parent
SPEED = float(sys.argv[2]) if len(sys.argv) > 2 else 0.93
voice = np.fromfile(work / "kokoro/af_heart.bin", dtype=np.float32).reshape(-1, 1, 256)
np.savez(work / "kokoro/voices.npz", af_heart=voice)
tts = Kokoro(str(work / "kokoro/model.onnx"), str(work / "kokoro/voices.npz"))
SR, GAP = 24000, 0.28


def trim(x):
    loud = np.flatnonzero(np.abs(x) > 0.01)
    return x[max(0, loud[0] - 600):loud[-1] + 1800]


def split_caption(s):   # long sentences become two or more captions, at commas
    if len(s) <= 62:
        return [s]
    parts, line = re.split(r"(?<=,) ", s), ""
    out = []
    for p in parts:
        if line and len(line) + len(p) > 62:
            out.append(line); line = p
        else:
            line = f"{line} {p}".strip()
    return out + [line]


t, chunks, segs = 0.6, [np.zeros(int(0.6 * SR), np.float32)], []
for s in json.loads((here / "script.json").read_text()):
    start, caps = t, []
    for i, sent in enumerate(re.split(r"(?<=[.?!]) ", s["text"])):
        if i:
            chunks.append(np.zeros(int(GAP * SR), np.float32)); t += GAP
        audio, _ = tts.create(sent, voice="af_heart", speed=SPEED, lang="en-us")
        audio = trim(np.asarray(audio, np.float32).ravel()); d = len(audio) / SR
        parts = split_caption(sent); n = sum(map(len, parts)); at = t
        for p in parts:
            caps.append({"t": round(at, 3), "end": round(at + d * len(p) / n, 3), "line": p}); at += d * len(p) / n
        chunks.append(audio); t += d
    segs.append({"id": s["id"], "step": s["step"], "start": start, "speechEnd": t, "end": t + s["after"], "captions": caps})
    chunks.append(np.zeros(int(s["after"] * SR), np.float32)); t += s["after"]
sf.write(work / "voice.wav", np.concatenate(chunks), SR)
(work / "timing.json").write_text(json.dumps(segs, indent=1))
print(f"{t:.1f}s", [(s["id"], round(s["speechEnd"] - s["start"], 1)) for s in segs])
