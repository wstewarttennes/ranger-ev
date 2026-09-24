# SmartKnob / truck control — plan + status

Last updated 2026-09-22. Code: `smartknob/firmware` (this repo) + `ranger-dashboard/src/knob`,
`src/agents`, `src/pioneer`. Hardware notes: `smartknob/README.md`, `manuals/pioneer-remote.md`.

## Working now (on the Mac, knob on USB)

- Custom knob firmware: haptic detents + end stops, round screen, push / hold, serial
  protocol. Stock firmware backed up (`smartknob/backup/`, local only).
- Knob menu (Pi-owned, `src/knob/menu.yaml`) + the same menu on screen via **☰**:
  - **CarPlay**: Volume, Track, Play/Pause, Mute, Siri, Source, Hang up — **dry run** until
    the Pioneer board exists
  - **Tabs**: switch dashboard tabs; push to step through a tab's buttons
  - **Agents**: herdr workspaces → tabs → live terminal; type, keys, push-to-talk
  - **Lights**: toggles — **stubs** (not wired to the X1 outputs)
  - **openpilot**: status only
  - **Voice assistant**: own Claude Code session (herdr workspace `assistant`, `~/dev`),
    answers read aloud from its `SAY:` line
- Speech-to-text: faster-whisper, local, no key. Answers spoken by the browser.

## To do

### 1. Pi deploy (needs the truck on + Tailscale)
**Use `ranger-dashboard/scripts/deploy-app.sh`, NOT `deploy.sh`** (deploy.sh writes a wrong
CAN HAT overlay + CAN/kiosk config on this Pi). Pi `config.yaml` already has: knob serial
by-id, rotation 2, agents → west-4. On install day:
- [ ] Pi SSH key → west-4 `authorized_keys` (+ west-4 in the Pi's known_hosts)
- [ ] Plug the knob into the Pi (via the powered hub)
- [ ] `scripts/deploy-app.sh` (syncs + rebuilds the image: pyserial, openssh, new code);
      compose mounts `/dev` for hot-plug and `~/.ssh` read-only for herdr over SSH
- [ ] Check logs: `knob: connected`, menu on the knob screen
- [ ] Inventory USB (`lsusb`) + power draw; find the "something else"
- [ ] Kiosk Chromium: allow the mic without a prompt (for voice)
- [ ] faster-whisper in the Pi image (`pip install .[voice]`), `agents.whisper_model: tiny.en`
      if base.en is too slow

### 2. Agents off the laptop → home server (west-4)
- [x] west-4 (M1 Max, 32GB, always on; user `westonstewart-tennes`, key `west_ha_ed25519` or
      the laptop's id_ed25519): herdr 0.7.5 as a LaunchAgent (`dev.herdr.server`), Claude
      Code + gh already there. NOT the HA host (no VM on it).
- [x] Pilot: `~/dev/ftf` copied (old one kept at `~/dev/ftf.old-2025-04`), 54 ftf Claude
      sessions + prefs/skills/hook copied, herdr `ftf` workspace rebuilt with `claude --resume`
      pre-typed (not run). Laptop attaches: `herdr --remote westonstewart-tennes@west-4`
- [ ] Check Claude is logged in on west-4 (first resume); answer the trust prompts
- [x] Wave 1 (2026-09-23): 26 projects + 31 workspaces + 51 Claude sessions moved (resume
      pre-typed). Deps rebuilt from the laptop's installs (npm ci; venvs via uv + pip freeze,
      python 3.14). Laptop folders renamed *.moved-to-west-4, laptop workspaces closed
- [ ] food: 4 laptop LaunchAgents (HA sync/inbody/monitor/foodlib deploy) need
      ~/.config/homeassistant/credentials.env on west-4 — Weston to copy; west-4 copy parked
      at ~/dev/food.not-yet-moved
- [ ] Wave 2: goblin (local servers/MCP), then ranger; retire laptop ftf (still open there)
- [x] `agents.herdr_host: westonstewart-tennes@west-4` in the Pi's config.yaml (Pi key: see §1)
- [ ] Laptop attaches to the same sessions with `herdr --remote`
- [ ] Voice assistant: consider a stricter permission mode than auto for the truck

### 3. Pioneer buttons (CarPlay menu → head unit)
- [ ] Parts arrive (below)
- [ ] 16k test on the W/R jack (uncut cable) — volume popup?
- [ ] Build volume up only, verify, then the rest — `manuals/pioneer-remote.md`
- [ ] Test whether Siri / Hang up need the ring instead of the tip
- [ ] `pioneer: enabled: true`, redeploy

### 4. Voice in the truck
- [ ] USB speakerphone on the hub; pick it as the kiosk's mic/speaker
- [ ] Later maybe: answers through the Pioneer speakers instead

### 4b. Knob power follows the Pi (Weston, 2026-09-23)
- [x] Firmware: no USB host for 15s -> motor + screen off, drop the power-hold latch (GPIO18)
      = off on battery; if USB power is still there without a host, deep sleep + check every
      10s. Plugging into a live Pi boots it. NOT FLASHED YET (flash via the Pi, truck on)
- [ ] Verify in the truck: truck off -> knob dark within ~15s; truck on -> knob back
- [ ] Knob must turn off when the Pi turns off and come back when it boots. Today it's
      USB-powered from the Pi; a Pi 5 can keep USB powered after shutdown while its supply
      is still connected. Options: Pi 5 EEPROM `POWER_OFF_ON_HALT=1` (cuts 5V on halt), and/or
      firmware sleep — screen + motor off when the dashboard goes quiet, wake on host traffic.

### 5. Later
- [ ] Lights: wire the menu toggles to the X1 generic outputs (see `manuals/lights.md`)
- [x] openpilot submenu (dashboard): status, road/driver camera full-screen, bookmark, settings
      switches, training data, reboot. Needs the Pi's SSH key on the comma (GithubSshKeys param)
- [ ] comma disk 90% full (1025 min of drives), 0 used for training — check uploads / comma prime
- [ ] Goblin TUI replaces herdr in the Agents slot

## Parts

| part | status |
|---|---|
| PC817 optocouplers (TAODAN 50-pack) | in cart |
| Resistor kit (ONJYHK 100 values; make 16k / 24k / 11k / 3.6k / 62k from pairs) | in cart |
| 3.5mm stereo male-male cable (Syncwire) | in cart |
| Perfboard, male header strip, F-F jumper wires, heat shrink | to order |
| Powered USB hub, 12V-fed (or with a 12V→5V adapter) | to order |
| USB speakerphone (Anker PowerConf) — keep out of direct sun (battery) | to order |
| USB fan: move off the Pi onto a dumb USB car charger | todo |
| Soldering iron, multimeter | if not already owned |

## Known issues

- 4 older dashboard tests fail (`test_hyper9` speed/motor, `test_vehicle_state` gear) —
  from other uncommitted work on speed/gear logic, not the knob.
- Pioneer resistor values are community-measured, not from Pioneer for the WC5700NEX.
- End-stop stiffness above 2 makes the knob spin itself; it's capped.
