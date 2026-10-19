#!/bin/sh
# Install readback on this Mac: LaunchAgent, Claude Code hooks, Tailscale HTTPS.
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/share/readback" "$HOME/Library/LaunchAgents"

# 0. python deps (Kokoro, the natural voice) + its model files (~350MB)
[ -x "$DIR/.venv/bin/python" ] || python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" -q install kokoro-onnx soundfile
K="$HOME/.local/share/readback/kokoro"; mkdir -p "$K"
R=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
[ -s "$K/kokoro-v1.0.onnx" ] || curl -sL -o "$K/kokoro-v1.0.onnx" "$R/kokoro-v1.0.onnx"
[ -s "$K/voices-v1.0.bin" ] || curl -sL -o "$K/voices-v1.0.bin" "$R/voices-v1.0.bin"

# 1. the server, kept running by launchd
PLIST="$HOME/Library/LaunchAgents/dev.ranger.readback.plist"
sed -e "s#__DIR__#$DIR#g" -e "s#__HOME__#$HOME#g" "$DIR/dev.ranger.readback.plist" >"$PLIST"
launchctl bootout "gui/$(id -u)/dev.ranger.readback" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "server: http://127.0.0.1:8095"

# 2. hooks: Stop + Notification -> hook.sh, next to whatever hooks are already there
cp "$HOME/.claude/settings.json" "$HOME/.claude/settings.json.bak-readback"
python3 - "$DIR/hook.sh" <<'PY'
import json, sys, pathlib
p = pathlib.Path.home() / ".claude/settings.json"
s = json.loads(p.read_text())
cmd = f"sh '{sys.argv[1]}'"
for event in ("Stop", "Notification"):
    groups = s.setdefault("hooks", {}).setdefault(event, [])
    if not any(h.get("command") == cmd for g in groups for h in g.get("hooks", [])):
        groups.append({"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 5}]})
p.write_text(json.dumps(s, indent=2) + "\n")
PY
echo "hooks: added to ~/.claude/settings.json (backup: settings.json.bak-readback)"

# 3. HTTPS on the tailnet only (serve, not funnel -> not on the internet)
TS=/Applications/Tailscale.app/Contents/MacOS/Tailscale
"$TS" serve --bg http://127.0.0.1:8095
"$TS" serve status
