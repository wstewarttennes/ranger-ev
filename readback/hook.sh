#!/bin/sh
# Claude Code hook (Stop + Notification): hand the event to the readback server and get out
# of the way. Never blocks Claude: the POST runs detached, with every stream closed.
[ -n "${READBACK_SKIP:-}" ] && exit 0      # the server's own summarizer session
f="$(mktemp "${TMPDIR:-/tmp}/readback.XXXXXX")" || exit 0
cat >"$f"
(
  curl -s -m 3 -X POST -H 'Content-Type: application/json' --data-binary @"$f" \
    "${READBACK_URL:-http://127.0.0.1:8095}/hook"
  rm -f "$f"
) >/dev/null 2>&1 </dev/null &
exit 0
