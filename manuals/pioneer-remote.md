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

| button | R (nearest E24) | GPIO | press |
|---|---|---|---|
| volume up | 16k | 23 | 50ms |
| volume down | 24k | 24 | 50ms |
| next track | 8.2k | 25 | 50ms |
| prev track | 11k | 5 | 50ms |
| mute | 3.6k | 6 | 50ms |
| play / pause | 62k | 26 | 50ms |
| voice (Siri / Google) | 6.8k | 27 | 1000ms — may be on the **ring**, test |
| source | 1.2k | 12 | 50ms |
| hang up | 5.6k | 4 | 50ms — may be on the **ring**, test |

Pins avoid the CAN HAT (spi1 = GPIO 16–21, interrupts 13 + 22) and I2C (2, 3). Change any
of them, or leave a button unwired, in `config.yaml`:

```yaml
pioneer:
  enabled: true
  buttons:
    hang_up: {gpio: null}   # not wired: stays a dry run
```

## Parts

PC817 ×9, 680Ω ×9, the resistors above (an E24 assortment kit covers them), perfboard,
a 3.5mm stereo male cable to cut, female jumper wires to the Pi header.
