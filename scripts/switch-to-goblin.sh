#!/usr/bin/env bash
# Point the Ranger's voice at the goblin TUI mayor (tmux session goblin-pin-mayor).
# Run on the Pi:  bash scripts/switch-to-goblin.sh [--dry-run] [--config PATH] [--host USER@HOST]
#
# Adds goblin_host (= your herdr_host unless --host) and `voice_target: auto` to config.yaml,
# backs it up to config.yaml.bak first, restarts the readback service, and checks the session
# exists (tmux has-session only; it never types anything). herdr_host is never touched, so
# `auto` falls back to herdr whenever goblin can't be reached. Safe to run twice.
# Does NOT touch config.west4.yaml (add the same two keys there by hand).
#
# Env: RESTART_CMD (default: sudo systemctl restart ranger-readback), SSH_BIN (default: ssh),
#      CONFIG (default: ~/ranger-dashboard/config.yaml), GOBLIN_SESSION (default goblin-pin-mayor)
set -u

CONFIG="${CONFIG:-$HOME/ranger-dashboard/config.yaml}"
SSH_BIN="${SSH_BIN:-ssh}"
RESTART_CMD="${RESTART_CMD:-sudo systemctl restart ranger-readback}"
SESSION="${GOBLIN_SESSION:-goblin-pin-mayor}"
DRY=0
HOST=""

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --config) CONFIG="${2:?--config needs a path}"; shift ;;
    --host) HOST="${2:?--host needs a value}"; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "switch-to-goblin: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

[ -f "$CONFIG" ] || { echo "switch-to-goblin: FAILED, no config at $CONFIG" >&2; exit 2; }

herdr_line="$(grep -E '^[[:space:]]*herdr_host:' "$CONFIG" | head -1)"
indent="$(printf '%s' "$herdr_line" | sed -E 's/^([[:space:]]*).*/\1/')"
herdr_host="$(printf '%s' "$herdr_line" | sed -E 's/^[[:space:]]*herdr_host:[[:space:]]*//; s/[[:space:]]+#.*$//; s/^["'\'']//; s/["'\'']$//')"
existing_goblin="$(grep -E '^[[:space:]]*goblin_host:' "$CONFIG" | head -1 \
  | sed -E 's/^[[:space:]]*goblin_host:[[:space:]]*//; s/[[:space:]]+#.*$//; s/^["'\'']//; s/["'\'']$//')"

host="${HOST:-${existing_goblin:-$herdr_host}}"
[ -n "$host" ] || { echo "switch-to-goblin: FAILED, no herdr_host in $CONFIG; pass --host USER@HOST" >&2; exit 2; }

add=()
grep -qE '^[[:space:]]*goblin_host:' "$CONFIG" || add+=("goblin_host: $host")
grep -qE '^[[:space:]]*voice_target:' "$CONFIG" || add+=("voice_target: auto")

check="$SSH_BIN -o BatchMode=yes -o ConnectTimeout=5 $host tmux has-session -t =$SESSION"

if [ "$DRY" = 1 ]; then
  if [ ${#add[@]} -eq 0 ]; then echo "dry-run: $CONFIG already has goblin_host and voice_target; nothing to change"; fi
  for l in "${add[@]+"${add[@]}"}"; do echo "dry-run: would add to $CONFIG: ${indent}$l"; done
  [ ${#add[@]} -gt 0 ] && echo "dry-run: would back up to $CONFIG.bak and run: $RESTART_CMD"
  echo "dry-run: would check: $check"
  exit 0
fi

changed=0
if [ ${#add[@]} -gt 0 ]; then
  cp "$CONFIG" "$CONFIG.bak" || { echo "switch-to-goblin: FAILED, couldn't back up $CONFIG" >&2; exit 2; }
  tmp="$(mktemp "$CONFIG.XXXXXX")"
  if [ -n "$herdr_line" ]; then          # right after herdr_host, same indent
    while IFS= read -r line || [ -n "$line" ]; do
      printf '%s\n' "$line"
      if [ "$line" = "$herdr_line" ]; then for l in "${add[@]}"; do printf '%s%s\n' "$indent" "$l"; done; fi
    done < "$CONFIG" > "$tmp"
  else
    { cat "$CONFIG"; for l in "${add[@]}"; do printf '%s\n' "$l"; done; } > "$tmp"
  fi
  cat "$tmp" > "$CONFIG" && rm -f "$tmp"
  changed=1
  $RESTART_CMD >/dev/null 2>&1 || echo "switch-to-goblin: warning, restart command failed: $RESTART_CMD" >&2
fi

if $check >/dev/null 2>&1; then
  if [ "$changed" = 1 ]; then echo "switch-to-goblin: OK, voice now targets $SESSION on $host (auto, herdr fallback kept)"
  else echo "switch-to-goblin: OK, already set up; $SESSION is up on $host"; fi
  exit 0
fi
echo "switch-to-goblin: FAILED, can't see tmux session $SESSION on $host; config is written but auto mode will fall back to herdr until it's up" >&2
exit 1
