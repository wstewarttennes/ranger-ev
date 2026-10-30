# Off the laptop — inventory + grill (goblin inbox 2191)

Weston, 2026-10-30: "right now this setup relies on me having the laptop open. I'd love to get off of that."
Status: inventory done, grill in progress. **Nothing built yet** — spec + migration plan come after the grill, build only on his go.

## What depends on the laptop (westons-macbook-pro-1, 100.93.216.123)

Truck-facing (these break when the lid closes / laptop leaves the network):

| thing | where it's wired | notes |
|---|---|---|
| readback server :8095 | launchd `dev.ranger.readback`, `tailscale serve` → https://westons-macbook-pro-1.tail125d.ts.net | Pi `config.yaml:132` + west-4 `config.west4.yaml:62` point `readback_url` here. Server shells out to local `herdr`, `claude -p` (haiku summaries), reads `~/.claude/sessions`. STT/TTS already on west-4. |
| Claude hooks | laptop `~/.claude/settings.json`: Stop/Notification → `readback/hook.sh`, SessionStart → `herdr-agent-state.sh` | readback only hears sessions on the box the hooks run on |
| herdr | 52 workspaces / 168 panes, incl. `assistant` (truck-assistant, readback's MAIN) and `ranger` | Pi `config.yaml:129` `herdr_host: wstewarttennes@100.93.216.123`; west-4 dashboard `config.west4.yaml:59` same (via `~/.ssh/ranger_herdr`, `from=` west-4 only) |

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
