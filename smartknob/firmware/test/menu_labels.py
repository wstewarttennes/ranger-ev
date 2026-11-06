"""Every string the knob menu can show from menu.yaml, one per line (as the dashboard sends it)."""
import sys

import yaml

def walk(nodes, top):
    if not top:
        yield "< Back"
    for n in nodes:
        label = str(n["label"])
        if n.get("kind") == "toggle":
            yield f"{label}: off"
            yield f"{label}: on"
        else:
            yield label
        for opt in n.get("options") or []:
            yield str(opt)
        if n.get("children"):
            yield from walk(n["children"], False)

def ascii_label(t):
    # what the dashboard's serial bridge sends (src/knob/serial_knob.py _ascii, MAX_LABEL 22)
    for a, b in {"‹": "<", "›": ">", "·": "-", "▲": "UP", "▼": "DOWN", "⏭": "NEXT", "⏮": "PREV"}.items():
        t = t.replace(a, b)
    return t.encode("ascii", "replace").decode()[:22]

seen = set()
for s in map(ascii_label, walk(yaml.safe_load(open(sys.argv[1])), True)):
    if s not in seen:
        seen.add(s)
        print(s)
