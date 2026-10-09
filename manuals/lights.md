# Reverse lights + regen brake lights

Reverse is **motor direction** (X1 Reverse input), NOT the trans reverse gear — so the M5OD
reverse switch is useless here. Both light circuits get driven by the **X1's two digital outputs**
(manual p.34–35: "up to two of Warning Alarm, Brake Lights, Deceleration Lights, Cooling"):

| X1 output | K1 pin | Use |
|---|---|---|
| Digital Output 1 | **K1-30** (ORG/RED) | **reverse lights first** (Part 1) — wire's already there |
| Digital Output 2 | **K1-31** (not in our harness table — may need a pin/wire added) | regen/decel brake lights later (Part 2) |

**Plan of record (2026-10-09): start reverse on K1-30.** K1-30 already has a wire, K1-31 probably
needs an Ampseal pin + crimper, and decel lights aren't urgent since regen isn't electrically
active yet (see "Regen investigation" below). When decel lights happen, they go on K1-31.

Relay coil for each: **K1-10 (+12V out) → coil → K1-3x**. The X1 grounds the output to fire the relay.

⚠️ **Don't assign a Generic Output in SmartView until its relay is wired** — the X1 throws a
*blocking* fault (AL35/AL36) if an output is assigned with nothing on it.

⚠️ Ford wire colors are typical, not guaranteed on this truck — **verify every wire with a
meter/test light before splicing.**

---

## Part 1 — Reverse lights (instant on R select)

Goal: lights on the moment reverse is selected, no throttle needed. Driving them from the X1
output does that — it follows the Reverse input directly, independent of the Pi.

### Step 1: Figure out how reverse actually gets selected
- [ ] SmartView → Monitor → Real-Time Data → **Inputs**. Select reverse the way you normally do.
- [ ] Does **Digital Input 3 (K1-6)** go green? (manual p.24)
  - **yes** → there's a physical F/R signal on K1-6. Use it as the Activation Switch (Step 4, option A).
  - **no** (reverse is purely a software/display setting) → use the Alarm function with the
    **Reverse** activation condition (Step 4, option B).
- [ ] Note which one here: ________

### Step 2: Use the K1-30 wire (ORG/RED)
- [ ] Find the **ORG/RED** wire in **K1 pin 30** at the X1's 35-pin Ampseal. That's Digital Output 1.
- [ ] While you're there, look at **pin 31**: wire or empty? If empty, it needs an Ampseal
      terminal + 18 AWG wire + the Ampseal crimper before decel lights can go on it (later, not now).

### Step 3: Find the wire to the reverse bulbs
- [ ] Old auto's neutral-safety/reverse plug may still dangle on the driver-side trans tunnel /
      frame rail (4-ish wires: pair = start, pair = reverse lights). May have been cut out.
- [ ] Ford reverse-light wire is usually **black/pink** — confirm, don't trust color.
- [ ] Confirm from the back: pull the reverse bulb socket, trace forward, OR jump 12V onto a
      suspect wire and see if **both** reverse bulbs light.
- [ ] Harness gone? Run a new 16–18 AWG wire back to the tail light reverse feed (both sides).

### Step 4: Wire the relay + configure
```
K1-10 (RED/BLU, +12V out) → relay 86
K1-30 (ORG/RED, Digital Out 1) → relay 85
12V SWITCHED bus → 10A fuse → relay 30
relay 87 → reverse bulb wire
```
- [ ] SmartView: Configure → System → **Generic Outputs** → pick function → **Digital Output 1**
  - **option A** (K1-6 is live): Lights function, Activation Switch = **Digital Input 3 [K1-6]**
  - **option B** (no K1-6): Alarm function, Activation Condition = **Reverse** only
- [ ] Save, re-archive clone.

### Step 5: Test
- [ ] Key on, select R (no throttle) → reverse lights on immediately.
- [ ] Select D / N → off. Key off → off.
- [ ] No AL35 fault in SmartView.

### Dashboard R/D without throttle (separate fix, same session)
Right now the dash gear only shows R/D once the motor spins — it falls back to signed RPM
because the selector bits aren't calibrated (`ranger-dashboard/src/state/vehicle.py` `gear`).
To make it instant:
- [ ] SmartView: map the X1 **Configurable TPDO1 (0x485)** — it currently isn't mapped (same
      reason 12V key voltage reads 0). Make sure slot 2 = the switch-states word.
- [ ] Pi on: flip F → N → R while watching `switch_states_raw` in `curl http://ranger:8088/api/state`.
- [ ] Put the bit that toggles for each in `ranger-dashboard/config.yaml` →
      `switch_fwd_mask` / `switch_rev_mask`, restart container.
- [ ] If reverse is software-only (no K1-6), the switch-states word may not move — then we need a
      different X1 signal for direction. Figure out in Step 1 first.

---

## Part 2 — Brake lights on regen

The X1 has a built-in decel lights output. Reverse took **K1-30**, so decel goes on **K1-31** (Digital Output 2 — add the Ampseal pin + wire first). It can't drive bulbs directly,
so it switches a small relay.

### ⚠️ Gotcha: brake + turn share the same rear bulb
On the '86 Ranger, power goes **brake switch → turn signal switch (column) → rear bulbs**.
Putting 12V directly on the rear bulb wires breaks turn signals while "braking".
**Inject at the brake switch OUTPUT wire** (between the pedal switch and the column) so the
turn signal switch still does its job.

### Step 1: Find the brake switch output wire
- [ ] At the brake pedal switch (top of pedal): one wire always hot, one hot only when pedal down.
- [ ] Meter: key on, pedal up → 0V, pedal down → 12V on the **output** wire. That's the tap point.

### Step 2: Wire the relay
Standard 12V automotive relay (Bosch-style, 30/87/85/86).
```
K1-10 (RED/BLU, X1 +12V out) → relay 86
K1-31 (Digital Out 2, decel) → relay 85
12V SWITCHED bus → 5–10A fuse → relay 30
relay 87 → diode (1N5400, stripe toward brake wire) → brake switch OUTPUT wire
```
- [ ] Diode stops the relay back-feeding anything else on the brake circuit.
- [ ] 18–20 AWG is fine for the coil side; 16–18 AWG for 30/87.

### Step 3: Enable the output in SmartView
- [ ] Configure → System → **Generic Outputs** → function **Deceleration Lights** → **Digital Output 2** (manual p.34–35).
- [ ] Only do this AFTER the relay is wired (else blocking fault AL36).
- [ ] Look for a regen threshold so light lift-off drag doesn't flash the brake lights constantly.
- [ ] Save + re-archive the clone.

### Step 4: Test
- [ ] Pedal brake → brake lights (normal path still works).
- [ ] Turn signal on + pedal brake → that side still flashes.
- [ ] Driving, profile **H**, lift off at ~30 mph → brake lights on, relay clicks.

---

## Regen investigation (ties into Part 2)

Open question: is lift-off decel **real regen** (energy back into the pack) or just motor drag?
Dashboard logs from 2026-09-02 showed DC bus current never going negative (~+5A while coasting),
but the drive-mode profiles do set neutral regen torque — so the dashboard current decode may be
what's wrong.

Ways to settle it:
- [ ] **SmartView Monitor while driving** (passenger holds laptop): profile H, lift off at ~30 mph,
      watch battery/DC current. Negative = real regen.
- [ ] **DC clamp meter** on a pack cable, same test.
- [ ] **Decel relay** (Part 2): X1 only fires K1-31 when regenerating. Clicks on lift-off = strong evidence.
- [ ] Next time the Pi's on: `curl http://ranger:8088/api/regen` → `regen_seen`, `most_negative_kw`.
