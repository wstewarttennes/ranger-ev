# Build day: Pioneer buttons + remote start

Two small opto circuits, one soldering session. Both use PC817 optocouplers: the PC817's
LED side is driven by a computer pin, its output side just "presses" something.

- **Pioneer (A):** the **Pi** presses the head unit's buttons through its W/R jack.
  Full reference: `pioneer-remote.md`.
- **Remote start (B):** the always-on **ESP32** presses the truck's on/off button, and
  watches switched 12V to know if the truck is on. Config: `../esp32/ranger-esp32.yaml`.

Keep A and B as **separate circuits**, even on the same perfboard: nothing on the Pioneer
side connects to anything on the remote-start side.

**Safety:** do all of this with the truck **off and the HV disconnect pulled**. Every 12V
feed gets a fuse. Nothing here touches the HV pack.

## PC817 pinout (both parts)

```
   dot/notch
   ┌──●──────┐
 1 │ anode   │ 4  collector   (output +)
 2 │ cathode │ 3  emitter     (output -)
   └─────────┘
 pins 1-2 = the LED (computer side)     pins 3-4 = the "switch" (the thing it presses)
```

---

## A. Pioneer buttons (Pi-driven)

### A1. Test first, no soldering
1. Radio on. Stereo 3.5mm cable into the **W/R** jack on the back of the Pioneer.
2. Hold a **~16kΩ** resistor (15k + 1k twisted together) across the cable's **tip** and
   **sleeve**. The volume popup should appear.
3. Nothing happens? Look for a steering-wheel-control setting on the head unit before going on.

### A2. Cable
4. Cut one end off the cable, strip ~3cm, strip each inner wire.
5. Multimeter on continuity: find which wire goes to the plug's **tip** and which to the
   **sleeve** (usually the braid). Tape off the third (ring) wire but keep it.

### A3. Board
6. On the perfboard make two long rails: **TIP rail** and **SLEEVE rail**. Solder the
   cable's tip wire to one, sleeve wire to the other.
7. A row of male header pins: one per button + one **GND**. These go to the Pi.

### A4. First channel: volume up only
8. Header "vol up" → **680Ω** → PC817 **pin 1**. PC817 **pin 2** → header **GND**.
9. PC817 **pin 4** → **15k + 1k** (16k) → **TIP rail**. PC817 **pin 3** → **SLEEVE rail**.
10. **Check, cable unplugged:** TIP↔SLEEVE reads **open (OL)**. Put 3.3V (Pi pin 1) on the
    "vol up" header pin and GND on GND → TIP↔SLEEVE now reads **~16k**.
11. **For real:** header → Pi (vol up → **pin 16**, GND → **pin 6**), cable into the W/R jack.
    Then Claude sets `pioneer: enabled: true` and redeploys → knob **CarPlay → Volume** → turn.

### A5. The rest
12. Repeat A4 for each button: its own PC817 + 680Ω + resistor, same rails, same GND.

| button | resistor (from the kit) | Pi header pin |
|---|---|---|
| volume up | 15k + 1k | 16 |
| volume down | 22k + 2k | 18 |
| next track | 8.2k | 22 |
| prev track | 10k + 1k | 29 |
| mute | 3.3k + 300Ω | 31 |
| play / pause | 56k + 5.6k | 37 |
| Siri | 6.8k (may need the **ring**, test) | 13 |
| source | 1.2k | 32 |
| hang up | 5.6k (may need the **ring**, test) | 7 |
| **GND** | | 6 |

13. Heat-shrink the resistor pairs and cable end, tuck it behind the dash.

**Never** connect the Pi's GND to the TIP/SLEEVE side. The optocouplers are the only link.

---

## B. Remote start (ESP32-driven)

### B1. Check the on/off button (5 min, before buying/soldering anything else)
The button feeds the **blue 12V latching relay module** (GODIYMODULES "bistable / touch",
bought Jun 2026): the little 8-pin chip is the flip-flop, the white 3-pin plug is the
external trigger, and it's **low-level trigger** (pull the trigger pin to the board's GND
for a moment = toggle). The button almost certainly sits on that plug. So the ESP32 just
pulls the same trigger pin to GND through a PC817, and the board stays the one thing that
knows the state. The trigger current is a few mA, so a PC817 is plenty.
1. Find the two wires on the truck's on/off button (they should run to the blue board's
   white trigger plug: trigger pin + GND).
2. Multimeter on **DC volts** across the two button wires with the truck off: note the voltage.
3. Multimeter on **DC amps** (10A socket first, then mA if tiny) across the same two wires:
   that's the current the button switches when pressed. The truck may turn on, that's fine.
   - **Under ~30mA:** a PC817 can press it. Continue with B4 as written.
   - **Over that:** use a small 5V relay module instead of the PC817 in B4 (same wiring
     idea: its contacts across the button).
4. Note which button wire is **more positive** (the higher voltage side): that one gets PC817 pin 4.

### B2. Flash the ESP32 (at the desk, USB to the laptop)
5. `cd ~/dev/ranger/esp32 && cp secrets.yaml.example secrets.yaml` and fill it in: home
   Wi-Fi, and `openssl rand -base64 32` for the api key.
6. `esphome run ranger-esp32.yaml` (install first with `brew install esphome` if needed).
7. Home Assistant → Settings → Devices: **Ranger ESP32** shows up. Adopt it. You now have
   `switch.ranger_power` and `binary_sensor.ranger_system_on`. Claude can help with any of this.

### B3. Power (constant 12V, NOT switched)
8. Truck **constant** 12V → **1A fuse** → buck converter **12V in**.
9. Buck **5V out** → ESP32 **VIN**. Buck **GND** → ESP32 **GND** → truck ground.
10. ESP32 powers up and shows online in HA with the truck off.

### B4. The "press" (PC817 across the button)
11. ESP32 **GPIO23** → **330Ω** → PC817 **pin 1**. PC817 **pin 2** → ESP32 **GND**.
12. PC817 **pin 4** → the button's **more positive** wire. PC817 **pin 3** → the button's
    other wire. These tap **onto** the existing button wires (parallel). Nothing gets cut,
    the button keeps working.
13. Test: HA → **Ranger Power** → on. The truck should turn on, exactly like a button press
    (it's a 0.4s pulse).

### B5. The "is it on?" feedback (second PC817)
14. Truck **switched** 12V (live only when the truck is on) → **2.2kΩ** → PC817 **pin 1**.
    PC817 **pin 2** → truck ground.
15. PC817 **pin 4** → ESP32 **GPIO25**. PC817 **pin 3** → ESP32 **GND**. No resistor
    needed (the ESP32's internal pull-up is on).
16. Test: **Ranger System On** in HA follows the truck. Now **Ranger Power** is a real
    on/off switch: it only presses the button when the state needs to change, so it can't
    get out of sync.

### B6. Optional: charge % in HA while the truck is off
17. SN65HVD230: **3V3**→VCC, **GND**→GND, **GPIO5**→D (TX), **GPIO4**→R (RX).
18. **Remove its 120Ω terminator** (jumper or desolder): the bus already has two.
19. CANH/CANL onto the **battery CAN pair** (the Pi's can0 side), short stub.

**Range:** at home the ESP32 uses home Wi-Fi. Away from home it needs its own connection
(an LTE ESP32 board, or a hotspot that stays on with the truck off).
