#!/usr/bin/env python3
"""Rebuilds the newest run of "ANIMJSON <clip> <run> <i>/<n> <chunk>" lines (tools/anim/convert.luau)
from Studio's log files and saves it as <out_dir>/<clip>.json.

  python3 tools/anim/fetch.py <clip> <out_dir>
"""
import glob, json, os, re, sys

clip, out = sys.argv[1], sys.argv[2]
pat = re.compile(rf"ANIMJSON {re.escape(clip)} (\d+) (\d+)/(\d+) (.*)$")
for log in sorted(glob.glob(os.path.expanduser("~/Library/Logs/Roblox/*.log")), key=os.path.getmtime, reverse=True):
    runs = {}
    for line in open(log, errors="ignore"):
        m = pat.search(line.rstrip("\n"))
        if m:
            run, i, n, chunk = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
            runs.setdefault(run, [n, {}])[1][i] = chunk
    complete = [r for r, (n, parts) in runs.items() if len(parts) == n]
    if complete:
        n, parts = runs[complete[-1]]
        data = "".join(parts[i] for i in range(1, n + 1))
        json.loads(data)  # must parse, or a chunk was cut
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, clip + ".json"), "w").write(data)
        print(f"{clip}.json: {len(data)} bytes in {n} chunks from {os.path.basename(log)}")
        break
else:
    sys.exit(f"no complete ANIMJSON {clip} run in Studio logs")
