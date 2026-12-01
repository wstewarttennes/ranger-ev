# Off the laptop — inventory + grill (goblin inbox 2191)

Weston, 2026-10-30: "right now this setup relies on me having the laptop open. I'd love to get off of that."
Status: inventory done, grill in progress. **Nothing built yet** — spec + migration plan come after the grill, build only on his go.

## What depends on the laptop (westons-macbook-pro-1, 100.93.216.123)

Truck-facing (these break when the lid closes / laptop leaves the network):

| thing | where it's wired | notes |
|---|---|---|
| readback server :8095 | launchd `dev.ranger.readback`, `tailscale serve` → https://westons-macbook-pro-1.tail125d.ts.net | Pi `config.yaml:132` + west-4 `config.west4.yaml:62` point `readback_url` here. Server shells out to local `herdr` (and, for the mayor, to tmux; see "Voice to the goblin mayor"), `claude -p` (haiku summaries), reads `~/.claude/sessions`. STT/TTS already on west-4. |
| Claude hooks | laptop `~/.claude/settings.json`: Stop/Notification → `readback/hook.sh`, SessionStart → `herdr-agent-state.sh` | readback only hears sessions on the box the hooks run on |
| herdr (fallback for the mayor) | 52 workspaces / 168 panes, incl. `assistant` (truck-assistant, readback's MAIN) and `ranger` | Pi `config.yaml:129` `herdr_host: wstewarttennes@100.93.216.123`; west-4 dashboard `config.west4.yaml:59` same (via `~/.ssh/ranger_herdr`, `from=` west-4 only) |

Not truck-facing but also laptop-only:

- MCP: `cityflavor-local` (localhost:8000 = ftf docker), `goblin-local` (localhost:8001 = finance_* docker stack), `slack` + `momentic` (npx, local). Remote ones (cityflavor-prod, goblin-prod, linear, justworks, quo, home-assistant via Nabu Casa) work from any box once authed.
- Docker: ~28 containers — ftf, goblin `finance_*` (backend/postgres/redis/celery_beat/goblin_daemon — daemon must never run on 2 boxes), dijondreams, credit_preview, headwind, etc.
- LaunchAgents: inbox-triage (hourly), west-monitor (10m), dev-hygiene, file-receipts, claude-snapshot, fantasy-football x2, food x4 (food.sync + inbody-push currently exit 1), monarch-bridge, ha-awake (`caffeinate -s` — the only thing keeping it awake now).
- Laptop: 18 cores / 48GB, 1TB free.

## Candidate boxes

- **west-4** (100.108.41.10) — reachable: `ssh westonstewart-tennes@west-4` works from the laptop (the "publickey" failure was the username, laptop user ≠ west-4 user). M1 Max MBP (MacBookPro18,2), 10 cores / 32GB, 201GB free, macOS 15.8.2, on AC, sleep 0, up 22 days. Already runs: whisper STT :8765, Chatterbox TTS :8766, dashboard mirror :8088 (https://west-4.tail125d.ts.net), herdr (one idle `assistant` ws), mosh, uv/python. Has claude 2.1.281 in `~/.local/bin` (not on non-login PATH, probably stale). Docker installed but daemon not running.
- **west-3** (100.78.88.30) — offline, last seen 1h ago, ssh times out. Needs Weston.
- **west-2-1** (100.125.43.13) — tailscale lists it, but tailscale ping + ssh time out. Needs Weston.

## History that matters

- 2026-09-23 everything moved to west-4, 2026-09-24 **reverted because it was too slow** (Weston). Latency is the thing to solve, not the moving.
- herdr has one global size = last client to resize — remote clients fight (see smartknob memory).

## Grill (one question at a time — he's driving; truck-assistant relays)

1. Scope — pick one: (a) just the truck stuff keeps working with the laptop closed (voice, assistant, agents menu), or (b) everything — all sessions, docker, MCP live on an always-on box and the laptop becomes a screen?
2. (moved up) Where is west-4 physically -- not on your home wifi (49ms away)? and was it the same place on 9/23?
2b. Box — west-4 ok? (yes/no; it's up and already has voice + whisper)
3. Last time was too slow — slow where: (a) typing into sessions from the laptop, (b) the truck, (c) both?
4. Laptop open — sessions run (a) only on the server, laptop just attaches, or (b) laptop keeps its own and the server has the truck/always-on ones?
5. Docker dev stacks (ftf, goblin local, dijondreams) — (a) stay on laptop, (b) move?
6. west-3 / west-2-1 — still around? worth turning back on? (yes/no)
7. OK to log the same Claude account into west-4 + update it? (yes/no)

Answers:
- Q5 (2026-10-30): docker stacks -- ideally everything runs in goblin (pipelines/previews); any local stacks still needed go to west-4, not the laptop.
- Pi key on west-4: yes. Turns out it's ALREADY authorized (authorized_keys line 3, the same `ranger-pi->mac` key). So the rc=255 from the Pi is something else -- best guess host key verification (Pi's known_hosts may only know `west-4` by name, not 100.108.41.10). Can't check: Pi offline since ~2h (truck off). Check next time it's on, don't loop.
- west-4 browser login: queued for Sunday (2026-11-01), Weston back at a desk.
- Q4 (2026-10-30): ideally ALL sessions off the laptop (laptop just attaches) -- but decide with the speed-test numbers.
- Q-tui (2026-10-30): (a) keep herdr for daily work; switch to goblin TUI only once GOB-193 is fully built and proven. Run west-4 latency tests with herdr + mosh now.
- Q3 (2026-10-30): slow = (a) typing into sessions from the laptop, a bit hard to use -- he thinks herdr itself. Wants to switch herdr -> goblin TUI; check if west-4 sessions through it beat herdr-over-ssh. Ticket: GOB-193 (herdr gap), related GOB-159 (interleaving). Don't file new.
- Q2 (2026-10-30): west-4 is at his house, plugged in, on tailscale. Laptop was in the truck on LTE during the baseline.
- Q7 (2026-10-30): ok to update + log in without his hands; browser login would be queued for a desk -- not needed, already logged in.
- Q1 (2026-10-30): ideally (b) everything on an always-on box, BUT worried it won't feel fast from the laptop -> test latency on west-4 first, before committing.

## Latency baseline (measured 2026-10-30, laptop -> west-4)

- tailscale ping 49ms, direct but via public IP 71.117.160.201 -- west-4 is NOT on the laptop's LAN (the Pi is, 192.168.1.196). Every ssh keystroke round-trips ~50ms+.
- ⚠️ the laptop was in the truck on the LTE hotspot during this (Weston) -- so the 49ms is mostly LTE, not west-4. Re-measure from home wifi; the real home->west-4 number is probably a few ms.
- fresh ssh connect ~0.85s. herdr CLI on west-4 itself ~28ms.

## Proposed experiments (nothing touches the real laptop setup or the truck config)

1. Typing feel -- scratch herdr workspace `latency-test` on west-4 running claude. Weston attaches from the laptop 3 ways: plain ssh, mosh (local echo prediction), and `herdr --remote`. Same short task in each, he rates it. Also scripted: send-text -> time until it shows in `pane read` (server side) vs on the laptop.
2. Agent turn speed -- same prompt, same model, laptop vs west-4, time to first token + full turn. Separates "network feels slow" from "box is slow" (west-4 is 10 cores/32GB vs laptop 18/48).
3. Readback from west-4 -- 2nd readback instance on west-4 (other port, own `tailscale serve` path), hooks only in the scratch session. Time Stop hook -> summary -> feed. Truck stays pointed at the laptop.
4. Truck path -- from the Pi, time `herdr pane read` over ssh to west-4 vs to the laptop (the Agents view polls every 50ms).
5. If 1 feels bad: try the laptop on the same network as west-4 (if possible) to see if it's distance or tooling.

Setup done 2026-10-30: claude on west-4 updated 2.1.281 -> 2.1.314. Over plain ssh it reports logged out (login keychain is locked in ssh sessions), but inside west-4's herdr it's logged in (weston@cityflavor.com, max) -- so sessions must start inside herdr, not from a bare ssh shell. Scratch workspace `latency-test` (w2, ~/dev/latency-test) created on west-4, not focused, nothing running in it yet.
Run each experiment twice: truck LTE and home wifi.

## goblin TUI vs herdr (checked 2026-10-30, goblin main @ 3879313b)

What it is today: `goblin tui` (goblin/tui/, merged to main in 8a19021a -- GOB-193 still says "unmerged branch", that's stale). Textual app: businesses -> pipelines -> stage tabs, blocked-first sidebar, attach (enter) / detach (ctrl+o), answer an agent's question without attaching (`a`). Scrollback now exists (pyte HistoryScreen + scroll_up/down) -- GOB-193 item 2 is partly done. Still missing: splits, starting a session (GOB-193 items 1+3).

Bigger gap than GOB-193 says: it only knows **goblin pipeline agents** (tmux `goblin-{agent_id}` on a worker). Weston's 52 herdr workspaces are ad-hoc interactive claude sessions -- the TUI can't see or start those. readback + the truck also talk to herdr's CLI (pane list / read / send-text / agent_status) -- they'd need a goblin equivalent.

Typing path -- why it would be SLOWER than herdr-over-ssh as built:
- keystroke: laptop TUI -> backend websocket (hellogobl.in or localhost) -> worker daemon -> spawns `tmux send-keys -H` per message (worker_daemon.py:188)
- echo back: daemon tails the pipe-pane log, polls every 0.5s (worker_daemon.py:435) -> backend -> TUI. That's up to 500ms before you see your own typing, plus 2 extra hops. herdr/mosh is laptop -> west-4 direct, mosh echoes locally.
- GOB-159 (two writers spliced into one stream) is the same stream.

To beat herdr it'd need: a direct path (TUI -> worker on the tailnet, backend only for state), a persistent PTY attach instead of send-keys-per-key, push-on-output instead of 0.5s poll (or capture-pane snapshots per GOB-159), and "any session" not just pipeline agents. Doable, but it's a real project -- not a config switch.

(Draft GOB-193 comment dropped -- Weston already posted his own.)

## Latency results, round 1 (2026-10-30, laptop + Pi in the truck on LTE)

| test | result |
|---|---|
| tailscale ping laptop -> west-4 | 36-49ms |
| raw `ssh -tt west-4 cat`, keystroke echo | p50 83ms (one run 139ms), max 286ms -- LTE jitter |
| herdr itself on west-4 (send-text -> on screen, no network) | p50 10ms incl. CLI spawn (CLI call alone ~5ms) |
| Pi -> laptop, one ssh + `herdr workspace list` | ~420-470ms (mostly ssh connect; the dashboard keeps its connection open so it doesn't pay this per call) |
| Pi -> west-4 ssh | **fails, rc 255** -- Pi's key not authorized on west-4 (needs Weston's ok) |
| claude haiku turn, laptop | 6.4-9.6s (LTE) |
| claude turn, west-4 | **can't run -- OAuth session expired**. `claude auth status` says logged in, the real call fails. Needs a browser login at a desk. |

Read: herdr is NOT the slow part (10ms). Over ssh, every keystroke waits a full round trip (80-140ms on LTE, few ms expected at home) -- that's "typing feels laggy". mosh fixes exactly this with local echo. Also suspect for 9/23: herdr's one-global-size means the laptop + truck clients attached to west-4 herdr at the same time fought over size -> full redraws on every switch (fixed later for the truck with the never-resize input client).

Scripted herdr-over-ssh attach couldn't be measured -- the client never echoed in a fake pty (likely waits on terminal capability replies). The typing-feel test needs Weston at a real terminal: `mosh westonstewart-tennes@west-4 -- ~/.local/bin/herdr` vs `ssh -t ...` vs `herdr --remote westonstewart-tennes@west-4`, workspace `latency-test`.

Pi -> west-4 FIXED 2026-10-31: rc=255 was "Host key verification failed" -- Pi's known_hosts had west-4 by name only. Added the ED25519 key under 100.108.41.10 (fingerprint fSGQGM7... matched the existing west-4 entry + the laptop's scan; backup ~/.ssh/known_hosts.bak-20261031). Works from the Pi and inside the dashboard container. Timing on truck LTE: Pi->west-4 ssh+herdr ~2.2s (tailscale ping 474ms, direct -- LTE was bad) vs Pi->laptop ~0.2s (same hotspot). Re-time at home.

Still to do: re-run at home wifi; readback-on-west-4 (blocked on claude login); Pi -> west-4 (blocked on key).

## Voice to the goblin mayor (GOB-593)

The mayor now runs in the goblin TUI as tmux session `goblin-pin-mayor`. Voice text for a MAIN
session (`READBACK_MAIN`, comma list, default `truck-assistant,mayor`) is typed into that session first;
herdr is the fallback. Every other session is still herdr only. The browser POSTs only
`{session_id, text}`; `readback/server.py` + `readback/voice_send.py` pick the target.

| Setting (env on the readback service) | Default | |
|---|---|---|
| `READBACK_VOICE_TARGET` | `auto` | `goblin`: goblin only, a failure is an error. `herdr`: herdr only, goblin is never touched. `auto`: goblin, then herdr if goblin fails (ssh error, no session, non-zero exit, 5 s timeout). Never both: after a goblin success herdr is not called. |
| `READBACK_GOBLIN_HOST` | `READBACK_HERDR_HOST` | where tmux runs. Empty/`localhost` runs tmux directly (readback is a laptop service); otherwise one `ssh` |
| `READBACK_GOBLIN_SESSION` | `goblin-pin-mayor` | matched exactly (`=name`), so no other tmux session can be hit |

West-4 / Pi config: those files (`config.yaml`, `config.west4.yaml`) are not in this repo. Add
`goblin_host: <same as herdr_host>` and `voice_target: auto` to each; on the Pi run
`bash scripts/switch-to-goblin.sh` (`--dry-run` first if you like; it backs up `config.yaml.bak`,
leaves `herdr_host` alone, restarts readback and only runs `tmux has-session`, never typing).
Set `RESTART_CMD` if the service isn't `ranger-readback`.

Text is cleaned before any send: control characters out, newlines to spaces, trimmed, empty is
rejected, over 2000 characters truncated (logged). A leading `/` is kept. It is typed with
`tmux send-keys -l` and submitted with a separate `Enter`; quotes and `$()` are data, not shell.
No idle detection: Claude Code queues input typed mid-turn.

Replies: unchanged. `hook.sh` still forwards every session's Stop/Notification to the server, which
speaks only MAIN sessions (others stay on the feed, quiet). The mayor must be named `mayor` or
`truck-assistant` (`/rename`), else its replies stay quiet. Blocked-prompt answering by voice still
needs a herdr pane.

Every send logs one line: `voice_send target=goblin|herdr fallback_reason=<none|ssh_error|no_session|nonzero_exit:N|timeout> ms=<n>`,
and the Voice page shows "sent via goblin" or "sent via herdr (fallback: <reason>)".

### Truck verification checklist
1. Mayor is running in `goblin-pin-mayor` (`tmux has-session -t =goblin-pin-mayor`) and is named `mayor`.
2. Say a short phrase to it, e.g. "what time is it". Expect: the Voice page says **sent via goblin**,
   the readback log has `voice_send target=goblin fallback_reason=none`, and the text shows in the TUI.
3. The mayor's reply is spoken aloud.
4. Fallback: `tmux kill-session` (or set `READBACK_VOICE_TARGET=herdr`) and say something; expect
   `sent via herdr (fallback: no_session)` (or `target=herdr fallback_reason=none` when forced).
5. Quotes in a phrase ("say it's \"fine\"") arrive literally, and a pause doesn't submit half a message.
6. **Herdr is safe to close** once `target=goblin` has been logged for a few real sends and one reply
   has been spoken. Removing herdr later = set `voice_target: goblin` and delete the fallback in `voice_send.deliver`.
