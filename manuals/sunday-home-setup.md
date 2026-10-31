# Sunday 11/1 — home setup (off-laptop, goblin 2191 / reminder 2207)

Goal: pick ONE primary box by numbers, get the others ready. No migration Sunday — that waits for his go.

## Who hosts what

| role | box |
|---|---|
| **primary**: herdr + every session, truck assistant, readback server + Claude hooks, MCP logins | winner of the tests below |
| **voice**: whisper STT :8765, Chatterbox TTS :8766, dashboard mirror | west-4 (already running, don't move) |
| **local docker** (only what goblin pipelines/previews can't cover) | a box that ISN'T the primary, so builds don't lag typing |
| laptop | just attaches (if the numbers say it's fast enough) |

## By hand on every box (~10 min each)

1. Plugged in. Lid open, or closed with a display attached (closed with nothing attached = it sleeps).
2. Settings → Battery → Options → "Prevent automatic sleeping when the display is off" on. Then `sudo pmset -c sleep 0 womp 1 autorestart 1`
3. Settings → General → Sharing → **Remote Login on** (west-2-1 refusing port 22 is probably this)
4. Tailscale app: logged in, "Launch at login" on. Admin console → that machine → **Disable key expiry** (HA's key expired before and changed its IP)
5. Laptop key: `ssh-copy-id <user>@<box>` (types the password once)
6. FileVault: after a power cut the box waits at the unlock screen and Tailscale is down. Decide: accept it, or turn FileVault off on the primary?
7. `claude` login in the browser **from the box's own screen** (over ssh the keychain is locked; sessions have to start inside herdr). west-4's has expired, so do it there too.
8. Primary only: Privacy → Local Network: allow python3 (the food jobs). Files & Folders / Full Disk → herdr (W tabs hung on 9/23)
9. Note the specs: `sysctl -n hw.model hw.memsize hw.ncpu; df -h /`

## Speed tests (laptop on home wifi, each box)

Setup on each box: `herdr workspace create --label latency-test` with `cat` running in it.

| # | test | good |
|---|---|---|
| 1 | `tailscale ping <box>` | direct, under 5ms |
| 2 | `python3 scripts/latency_echo.py ssh -tt <user>@<box> cat` (keystroke round trip) | p50 under 20ms |
| 3 | herdr send-text → on screen, run on the box (west-4: 10ms) | under 20ms |
| 4 | `claude -p "reply ok" --model haiku`, 3x on the box | ~ same as laptop |
| 5 | **Weston types** in `latency-test` via `mosh <box> -- herdr` vs `ssh -t <box> herdr`, rates 1–5 | 4+ |
| 6 | when the truck's home: Pi → box `ssh ... herdr workspace list` (also checks the Pi's ssh rc=255) | works, under 500ms |

Pick: best #5 score, then #2. Tie → more RAM/cores. Must come back on its own after `sudo reboot` (Tailscale up, herdr up) — test that on the winner.

Already known (from the truck's LTE, 10/30): herdr itself ~10ms, so the lag is the network round trip. mosh should hide it.
