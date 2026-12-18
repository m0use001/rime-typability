#!/usr/bin/env python3
"""Read an uiautomator XML dump and report EditText state.

The attribute order in the dump is not stable, so parsing with a single regex
that assumes "class comes before text" silently breaks. Parse properly here.

Usage: python dump-text.py <dump.xml>
Prints JSON: {"text": "...", "focused": true, "count": 2, "boxes": [[x,y],...]}
"""
import json
import re
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = f.read()
except OSError:
    print(json.dumps({"text": "", "focused": False, "count": 0, "boxes": []}))
    sys.exit(0)

nodes = re.findall(r"<node[^>]*>", data)
edits = []
for n in nodes:
    if 'android.widget.EditText' not in n:
        continue
    t = re.search(r'text="([^"]*)"', n)
    f = re.search(r'focused="(\w+)"', n)
    b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n)
    box = None
    if b:
        x1, y1, x2, y2 = map(int, b.groups())
        box = [(x1 + x2) // 2, (y1 + y2) // 2]
    edits.append({
        "text": t.group(1) if t else "",
        "focused": (f.group(1) == "true") if f else False,
        "box": box,
    })

out = {
    "text": edits[0]["text"] if edits else "",
    "focused": any(e["focused"] for e in edits),
    "count": len(edits),
    "boxes": [e["box"] for e in edits if e["box"]],
}
print(json.dumps(out, ensure_ascii=True))
