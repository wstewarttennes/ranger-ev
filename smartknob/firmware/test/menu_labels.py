"""Every string the knob menu can show from menu.yaml, one per line (as the dashboard sends it)."""
import sys
from pathlib import Path

import yaml

# the dashboard repo root (menu.yaml is in src/knob/), for its label cleanup
sys.path.insert(0, str(Path(sys.argv[1]).resolve().parents[2]))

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
    # exactly what the dashboard's serial bridge sends
    from src.knob.serial_knob import _ascii
    return _ascii(t)

seen = set()
for s in map(ascii_label, walk(yaml.safe_load(open(sys.argv[1])), True)):
    if s not in seen:
        seen.add(s)
        print(s)
