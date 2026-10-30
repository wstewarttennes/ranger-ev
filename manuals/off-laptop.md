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
2. Box — west-4 ok? (yes/no; it's up and already has voice + whisper)
3. Last time was too slow — slow where: (a) typing into sessions from the laptop, (b) the truck, (c) both?
4. Laptop open — sessions run (a) only on the server, laptop just attaches, or (b) laptop keeps its own and the server has the truck/always-on ones?
5. Docker dev stacks (ftf, goblin local, dijondreams) — (a) stay on laptop, (b) move?
6. west-3 / west-2-1 — still around? worth turning back on? (yes/no)
7. OK to log the same Claude account into west-4 + update it? (yes/no)

Answers:
