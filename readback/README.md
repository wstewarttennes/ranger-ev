# Readback

Talk back and forth with your Claude Code agents, on the phone or in the truck, without
reading the wall of text.

Every Claude session on the laptop runs `hook.sh` when it finishes a turn (Stop) or needs
you (Notification). `server.py` pulls the final reply out of the transcript, boils it down to
1-3 spoken sentences with `claude -p --model haiku`, and keeps a feed. Short replies are read
as-is; a reply with a `SAY:` line (the truck assistant) uses that line.

## Talking

The conversation loop (`static/voice.js`, the same code on the phone and in the truck):
reads an answer, beeps, listens until you stop talking, and types what you said into that
agent's session (+ Enter). Then the next answer. Instead of an answer you can say:
- **skip** / next / no (or just say nothing): move on
- **repeat**: read it again
- **more**: read the whole reply, not the summary
- **stop**: voice off

Speech to text is west-4's whisper server (`ranger-dashboard/stt-server`). Permission
prompts ("goblin needs your permission to use Bash") are read but never answered by voice.

## One setting for everywhere

When an agent answers: **Quiet** / **Read it** / **Talk** (read, then listen for yours).
Set it on the phone or the knob (Settings → Agent answers); it's shared. The phone also has
"This device talks" to keep just the phone quiet.

When it's on Quiet, one-offs:
- **Phone**: Talk now (everything new, then stops), Reply by voice on any card, Read new
- **Truck**: knob → **Read back** (press again to stop), or tap the overlay to answer the last one
- **Locked phone / Siri / Action Button**: the Shortcut below

## Install (on the laptop)

```sh
./install.sh
```
Does three things: a LaunchAgent (`dev.ranger.readback`, port 8095, localhost only), adds the
Stop + Notification hooks to `~/.claude/settings.json` (backup next to it), and
`tailscale serve` for HTTPS on the tailnet (not funnel, not on the internet).
Log: `~/.local/share/readback/readback.log`. Undo: `launchctl bootout gui/$(id -u)/dev.ranger.readback`,
remove the two `readback` hooks, `tailscale serve reset`.

Phone: Tailscale on, open `https://<laptop>.<tailnet>.ts.net`, Share → Add to Home Screen.
Truck: `agents.readback_url` in the dashboard's config.yaml, then deploy.

## iOS Shortcut ("talk to my agents")

Shortcuts app → new shortcut:
1. **Get Contents of URL**: `https://<laptop>.<tailnet>.ts.net/api/next?format=text`
2. **Speak Text**: Contents of URL
3. **Dictate Text** (stop listening: after pause)
4. **Get Contents of URL**: same host, `/api/reply`, Method POST, Request Body JSON,
   key `text` = Dictated Text
5. **Get Dictionary Value** `spoken` → **Speak Text**

Steps 3-5 answer the last one it read. Run it from Siri ("talk to my agents", works through
AirPods / CarPlay), the Action Button, or Back Tap. Works with the phone locked.

## API

| | |
|---|---|
| `POST /hook` | Claude Code hook input |
| `GET /api/feed` | last 100 items + settings |
| `GET /api/events` | server-sent events: `item`, `settings`, `heard` |
| `GET /api/next?format=text` | unheard items as one paragraph, marks them heard (`mark=0` to peek) |
| `POST /api/reply` | `{"text"}`: answer the last one `/api/next` read → `{"spoken"}` |
| `POST /api/transcribe` | audio (mp4 / webm) → `{"text"}` |
| `POST /api/send` | `{"session_id", "text"}`: type into that session + Enter. A main session (`READBACK_MAIN`, default `truck-assistant,mayor`) goes to the goblin tmux session first, herdr as fallback → `{"target", "fallback_reason"}` |
| `POST /api/heard` | `{"ids": [...]}` |
| `GET/POST /api/settings` | `{"mode": "off"\|"read"\|"talk", "muted": [project]}` |

Caveats: the laptop has to be awake. The phone web app only talks and listens while it's
open on screen (it keeps the screen on); for a locked phone use the Shortcut. In the truck,
a Bluetooth headset flips to its call profile while the mic is open.

## Voice target (goblin vs herdr)

| Env | Default | |
|---|---|---|
| `READBACK_MAIN` | `truck-assistant,mayor` | session names voice talks with and speaks |
| `READBACK_VOICE_TARGET` | `auto` | `goblin` / `herdr` / `auto` (goblin, herdr on failure) |
| `READBACK_GOBLIN_HOST` | `READBACK_HERDR_HOST` | tmux host (empty/localhost = local) |
| `READBACK_GOBLIN_SESSION` | `goblin-pin-mayor` | exact tmux session |

Each send logs `voice_send target=… fallback_reason=… ms=…`. Tests: `python -m pytest readback/tests scripts -q` (needs pytest; node optional).
See `manuals/off-laptop.md` for the truck checklist.
