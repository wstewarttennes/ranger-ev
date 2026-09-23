# X1 Inverter Liquid Cooling

Cooling loop for the NetGain/SME **AC-X1** inverter on the Ranger EV. The X1 is
conduction-cooled — it dumps all its heat out its flat aluminum base. The
**Inductive Autoworks cold plate** bolts to that base and carries the heat away
in coolant. This doc = the loop we built around it.

## Hardware

- **Cold plate:** Inductive Autoworks billet-aluminum plate for AC-X1/X120/X144.
  Ports = **1/8" NPT**. Mount bolts 1/4-20. X1 base → thermal grease → plate.
- **Coolant kit:** EV West `EVW-COOL` ($399). Contains:
  - **HC600** 12V DC brushless pump (480 L/h, 3m head, 10W, ~0.8A). 3-pin.
  - **10-tube aluminum radiator** + dual **RDH1225B** 120mm 12V fans. 4-pin each.
  - **1L aluminum reservoir** w/ sight glass.
  - AN-6 braided hose (10 ft) + AN-6 fittings, incl **2× 1/8" NPT→AN-6**
    (direct-fit to the cold plate).
- **Coolant:** 1 gal **50/50 automotive antifreeze**, aluminum-safe (OAT/HOAT).
  Plate is isolated from HV — plain coolant is fine. Pre-mixed 50/50, never tap water.

## Thermal targets (X1 manual, pg 36)

- Derate starts **80°C** heatsink → 50% current by 95°C. **Shutdown 95°C.**
- Faults: **AL10** >80°C (limiting), **AL8** >100°C (blocking).
- Suggested fan control: **activate 55°C / deactivate 45°C**.
- ⚠️ Thermal coupling is critical — good even layer of thermal grease between the
  X1 base and the plate. Bad grease reads as false overtemp.

## Loop order

**reservoir (bottom) → pump inlet → [pump] → cold plate → radiator → reservoir (top)**

- **Reservoir = highest point.** Pump draws from the **bottom** port (always
  flooded, never sucks air); radiator return comes into the **top** (air bubbles
  rise out into the res headspace).
- **Pump is directional** — flow arrow / axial port = inlet, side port = outlet.
  Bench-test in water if unsure (don't run dry >1-2s).
- Cold plate + radiator core + hoses = bidirectional, plumb whatever routes clean.

## Fittings / sealant

- **Only the 1/8" NPT ends into the cold plate get sealant** (PTFE tape or paste) —
  tapered pipe thread seals on the threads. 2 joints total.
- **All AN-6 fittings = DRY, no tape** — they seal on the 37° flare, snug + a hair.
- AN→BSPP adapters on pump/rad/res come pre-installed — leave them.

## Radiator / fan orientation + grille

- Fans mount on the **back (engine-bay) side** of the rad = pullers, airflow arrow
  pointing **toward the rear** (same way the truck moves air). Both fans same direction.
- **Grille block for aero is good** on an EV — the X1 rejects a fraction of what the
  old engine radiator did, and the fans do the work, so the open grille is just drag.
  BUT don't seal the rad in a dead-air box: give it a small dedicated **inlet +
  exhaust path** so the fans aren't breathing their own hot air.

## Wiring

Whole loop draws **< ~2A** (pump 10W + 2 fans). Pinouts (EV West plug schematic):

- **Pump (3-pin):** red = +12V, black = GND, white = tach (unused).
- **Fan (4-pin):** pin2 = +12V, pin1 (blk/white-dash) = GND, pin3 tach / pin4 PWM (unused).

### Option A — key-on (simplest, current setup)
- Join all three +12V → **one switched (ignition) circuit**, **5A fuse**.
- Join all three grounds → ground bus / chassis.
- Runs whenever the key's on. ⚠️ switched 12V, NOT constant (no battery drain when off).

### Option B — X1 temperature control (upgrade)
The X1 "Controller Cooling" generic output = **Digital Output 1 = K1-30**
(spare = Digital Output 2 = K1-31). It's **active-LOW** (sinks to ground, does NOT
source 12V) and has **NO internal flyback diode**.

- Relay **30** → switched 12V (5A fuse) → **87** → pump + fan +12V
- Relay **86** → switched 12V
- Relay **85** → **K1-30** (X1 pulls it to ground when hot → coil energizes)
- ⚠️ **flyback diode across 85↔86** (1N400x, band toward 86) — the digital output
  has no internal diode, the coil spike will kill it otherwise.
- SmartView: Configure → System → Generic Outputs → Cooling Fan → Digital Output 1
  → activate 55°C / deactivate 45°C.
- Note: K1-30 may be unpopulated in the standard K1 harness — check, add a TE
  AMPSEAL pin (770854-1) if empty.

## Fill / bleed / verify

1. Fill from the reservoir with 50/50, cap loose.
2. Bleed: jog the pump in short bursts, top off as air burps up, squeeze hoses to
   push bubbles to the res. Repeat till flow's steady and level stops dropping.
3. Leak-check at full pump — walk every joint, especially the NPT-into-plate ones.
4. Verify: inverter temp is on the dashboard (CAN). Run under load, watch it climb
   then hold well under 80°C. Fans should kick in and stall the rise.

## Status

✅ Cooling working (2026-08). Currently wired **key-on** (Option A). Optional TODO:
add relay + K1-30 for X1 temp control if fan noise / parasitic draw becomes a bother.
