# Pioneer wired-remote (knob → CarPlay menu)

The SmartKnob's **CarPlay** menu presses the Pioneer DMH-WC5700NEX's buttons through its
**W/R (wired remote) 3.5mm jack** on the back of the main unit. The head unit reads a
resistance between the plug's **tip** and **sleeve** as a button. Software:
`ranger-dashboard/src/pioneer/remote.py` (dry run until `pioneer: enabled: true`).

Resistor values are community-measured (bigevtaylor/arduino-swc, an Instructables DMH NEX
volume knob), **not** from Pioneer for this model — test before building.

## Test first (no soldering)

Radio on, 3.5mm **stereo** cable (two black rings) in the W/R jack, briefly touch a
~16k resistor across tip and sleeve → the volume popup should appear. If nothing happens,
look for a steering-wheel-control setting on the head unit.

## Per button

```
Pi GPIO ──680Ω──▶ PC817 pin 1 (anode)      PC817 pin 4 (collector) ──[R]── 3.5mm TIP
Pi GND  ────────▶ PC817 pin 2 (cathode)    PC817 pin 3 (emitter)   ─────── 3.5mm SLEEVE (head-unit ground)
```

All buttons sit in parallel on tip/sleeve. Idle = every optocoupler off = open circuit =
no button, so a Pi crash or loose wire can't hold anything down.

| button | R | from the ONJYHK kit (no 16k/24k/11k/3.6k/62k) | GPIO | Pi header pin | press |
|---|---|---|---|---|---|
| volume up | 16k | 15k + 1k in series | 23 | 16 | 50ms |
| volume down | 24k | 22k + 2k | 24 | 18 | 50ms |
| next track | 8.2k | 8.2k | 25 | 22 | 50ms |
| prev track | 11k | 10k + 1k | 5 | 29 | 50ms |
| mute | 3.6k | 3.3k + 300Ω | 6 | 31 | 50ms |
| play / pause | 62k | 56k + 5.6k | 26 | 37 | 50ms |
| voice (Siri / Google) | 6.8k | 6.8k | 27 | 13 | 1000ms — may be on the **ring**, test |
| source | 1.2k | 1.2k | 12 | 32 | 50ms |
| hang up | 5.6k | 5.6k | 4 | 7 | 50ms — may be on the **ring**, test |
| **ground** | | | GND | 6 (or 9, 14, 20, 25, 30, 34, 39) | |

"GPIO" is the number the software uses; "Pi header pin" is the physical position (pin 1 is
the square pad, next to the SD-card end, odd pins on the inside row). The LED resistor can be
anything 470Ω–1k from the kit.

Pins avoid the CAN HAT (spi1 = GPIO 16–21, interrupts 13 + 22) and I2C (2, 3). Change any
of them, or leave a button unwired, in `config.yaml`:

```yaml
pioneer:
  enabled: true
  buttons:
    hang_up: {gpio: null}   # not wired: stays a dry run
```

## Build order

1. **Test** (above). Don't cut or solder anything until the 16k test pops the volume.
2. **Cable.** Cut one end off, strip ~3cm, strip each inner wire. With the multimeter on
   beep/continuity, find which wire goes to the plug's **tip** and which to the **sleeve**
   (the outer shield braid, usually). The third (ring) wire: insulate it but keep it — voice
   / hang up may need it.
3. **Board rails.** On the perfboard make two long rails: a **TIP rail** and a **SLEEVE rail**.
   Solder the cable's tip wire to one, sleeve wire to the other. Separately, a row of male
   header pins: one per button + one **GND** (these go to the Pi).
4. **One channel first: volume up.**
   - PC817: the dot / notch marks **pin 1**. Pins 1–2 are on one side (LED), 3–4 on the
     other (switch), pin 4 opposite pin 1.
   - header pin "vol up" → 680Ω → PC817 pin 1 · PC817 pin 2 → header GND
   - PC817 pin 4 → 15k + 1k (the 16k pair) → TIP rail · PC817 pin 3 → SLEEVE rail
5. **Check it with the multimeter, cable unplugged:**
   - resistance TIP↔SLEEVE should read **open (OL)** — nothing pressed
   - put 3.3V (Pi pin 1) on the "vol up" header pin, GND on GND → TIP↔SLEEVE now reads ~16k
6. **Try it for real:** header → Pi (vol up → pin 16, GND → pin 6), cable → Pioneer W/R,
   set `pioneer: enabled: true` in config.yaml, redeploy, CarPlay → Volume → turn.
7. **Repeat** step 4 for the other buttons: each gets its own PC817 + LED resistor + button
   resistor, all onto the same TIP / SLEEVE rails and the same GND.
8. Cover the resistor pairs / cable end in heat shrink or tape, tuck it behind the dash.

**Never** connect the Pi's GND to the SLEEVE rail or anything on the Pioneer side — the
optocouplers are the only link, that's the point. Nothing here uses the Pi's 5V pins, and
GPIOs are 3.3V only. If the CAN HAT covers the header, use its pass-through pins (same
numbering).

## Parts

PC817 ×9, the resistor kit (LED resistors + button values/pairs above), perfboard, a
breakaway male header strip, a 3.5mm stereo male-to-male cable to cut, female-to-female
jumper wires, heat shrink or tape, soldering iron, multimeter.
