# Pop-up camper for the Ranger

DIY soft-wall pop-up that lives on the 7' bed, sleeps 2, and clears the EV West battery
box. Think **Hiatus / Go Fast / AT Habitat**, not Scout Kenai — the Kenai is ~1,280 lb and
built for full-size trucks, which a Ranger carrying ~330 lb of Tesla modules can't take.

**Status:** design v0. Parts list: `pop-up-camper-parts.md`. Factory dims are from the Ranger Station spec tables; **MEASURE** items are still guesses. 3D model: https://claude.ai/artifact/9dLLnLiHsFwWvyPioBKtbQ

## The idea in one picture

```
 side view, roof UP                              roof DOWN (driving)

          ┌───────────────────────────┐
          │  roof (lid, ~5" deep tray)│
          ├┐  canvas walls           ┌┤          ┌─────┐┌───────────────────────────┐
          ││  ~30-34" pop            ││          │ cab ││ roof ─ closes over mattress│
          ├┴──────── BED ────────────┴┤          │     │├───────────────────────────┤
  ┌─────┐ │▓▓▓ mattress ▓▓▓▓▓▓▓▓▓▓▓▓▓▓│          │     ││  shell (cab height)       │
  │ cab │ │  shell (cab height)       │          │     ││                           │
  │     │ │         ░stand/entry░     │          ├─────┴┴───┬─────────┬────────────┤
  ├─────┴─┴──┬─────────┬──────────────┤          │   bed    │ battery │            │
  │   bed    │ battery │    gear      │ ← tailgate
  └──────────┴─────────┴──────────────┘
```

- **Shell:** low aluminum box on the bed rails, top flush with the cab roof. Stays up all the time.
- **Bed:** platform at the shell top, full bed length (~83" x ~72" with the wings). Mattress
  stays on it when you drive; the roof closes over it. No cab-over needed.
- **Elevator bed** (default; Z-fold kept as an option in the model). The bed is one light
  platform — 1x1 aluminum frame + 1/4" ply or Coosa + 2–3" foam, roughly 50–70 lb all in
  (estimate) — that rests on the shell's top-rail ledge when down. By day it's pulled up into
  the pop-top by 4 cords at the corners → pulleys in the roof frame → one cleat or a small hand
  winch (2:1 purchase makes it easy). Whole bed length opens up, ~5'4" standing under the
  raised bed at the stock 32" lift, more with a taller lift.
- **Catch:** hanging the bed from the roof loads the roof, and the gas struts are sized to
  lift only the roof. So at camp the roof gets 4 **locking corner props** (telescoping or
  fold-out poles, like pop-up tent-trailer lift posts) — it then holds the bed and is stiffer
  in wind. Don't just up-size the struts, or the roof won't stay shut for driving.
- **Roof:** shallow lid, lifts ~30-34" on 4 gas struts, canvas walls with mesh windows.
- **Under the bed:** battery box (untouched, still serviceable) + gear.

## Why this layout

- The battery box is low (~9" + crossbars), so it doesn't fight any of this. Just keep its
  lid, the BMS, and the HV disconnect reachable.
- Bed-in-the-roof keeps you as far from the pack as possible and leaves the floor for gear.
- Soft walls + aluminum frame is the lightest thing that still gives standing room.
  **Target: camper ~225 lb dry, 300 lb hard ceiling.** Weight tricks stolen from the
  Radica Rover (170-230 lb): thin aluminum skin bonded with VHB instead of heavier panels,
  a honeycomb roof, and only as much tube as the load path needs.
- Wedge (hinged at the cab) was the simpler mechanism but you lose headroom at the back; flat
  lift means full height the whole length.

## Step 0 — measure + weigh (do this first)

**MEASURE** on the truck (these drive every other number):

| what | spec / guess | real |
|---|---|---|
| bed inside length at floor | **85.0"** (Ford spec) | |
| bed width at floor | **54.3"** (Ford spec) | |
| between wheel wells | **40.4"** (Ford spec) | |
| bed inside height, floor → rail | **16.6"** (Ford spec) | |
| ground → cab roof | **64.3"** (Ford spec, stock tires/springs) | |
| wheelbase / overall length / width | **113.9" / 187.6" / 66.9"** (Ford spec) | |
| ground → bed floor | ~29.5"? | |
| battery box (EV West) | **32.75" x 26.5" x 9.11"** | |
| battery box mounting | on 2 x 1.5" sq alu tubes, 2 more over the top welded to the bed → top of stack ~12.1" off the floor | |
| battery box: gap from bulkhead | ? | |
| bed rail construction — stake pockets? how thick? | ? | |
| door-jamb sticker **GVWR** | ? | |

**WEIGH** at a CAT scale (truck stop), each axle, with the battery box in and a full "trip"
load. Payload left = GVWR − that number. Camper + 2 people + gear has to fit in it.

- Pack is ~6 × 55 lb ≈ 330 lb + box + crossbars already in the bed.
- The truck already **sits leaning left** (open issue). Sort that out before adding a camper,
  and plan on **helper springs** (add-a-leaf or air bags) either way.

## Step 1 — cardboard/lumber mockup

Before cutting aluminum, screw together a 2x2 frame of the shell and sit in it:
- Can you sit up on the bed with the roof at max pop?
- Standing height at the rear: rail (~17") + shell above rail + pop. Want ~72"+.
- Where does the rear bed panel fold to? Does it clear the battery box?
- Where's the HV disconnect relative to the frame?

## Step 2 — shell frame

- **6061-T6 square tube**. 1/8" wall only where the load goes: base sill, corner posts, and
  the top rail that carries the bed (1.5" there). Everything else (mid uprights, window
  frames, hatch) is 1" x 1" x 1/16" wall. TIG / spool gun.
- **Base sill** = rectangle sitting on the bed rails, with a rubber strip under it.
- **Uprights** at the 4 corners + 1-2 per side. Diagonals/gussets on the front wall (that's
  what keeps the box square on bumps).
- **Top rail** at cab-roof height, with an inward **ledge** (angle) all the way around for the
  bed panels to sit on. This rail carries 2 people (~350 lb+) — beef it up, don't skimp.
- **Mounting:** clamp to the bed rails like every commercial one, AND if the battery
  crossbars go to the frame, tie the shell uprights into them. That's way stronger than the
  sheet metal rails. **MEASURE** what they're welded to.
- Front wall: leave a **pass-through / window** to the cab rear window.

## Step 2b — wingwalls + see-through walls (Tune M1 style)

- **Wingwalls:** above the bed rail the shell bumps out ~5" per side (the Tune M1 calls this
  "Wingwall"). Outrigger tubes off the sill at each post, a bottom rail out at the wing, walls go
  up from there. Bed goes from ~62" to ~72" wide (a king is 76"). Keep the total width inside
  the mirrors — **MEASURE** mirror to mirror.
- **See-through walls:** smoked **polycarbonate** (Lexan), UV-coated, ~3/16". About half the
  weight of glass and doesn't shatter. Scratches easier, and it grows/shrinks with heat, so
  mount it with oversized holes + a rubber gasket or a bonded frame, never tight bolts.
  Tempered glass is the premium option (what Tune offers) but adds very roughly 60-100 lb.
  Acrylic = no, it cracks.
- **Awning doors:** 2 per side, hinged at the top rail, gas struts, full-panel poly in an
  aluminum edge frame. The front bay stays fixed with a diagonal brace — without a stiff skin
  the frame needs that bracing.
- Privacy/heat: curtains or reflective panels inside for night + hot sun.

## Step 3 — skin, rear door, windows

- **0.040" 5052 aluminum sheet** skin, bonded to the frame with **3M VHB** + Sikaflex at the
  edges, few or no rivets (Rover-style). Lighter and tougher than 3mm ACM.
  Fallback: **3mm ACM** ("Dibond") — easier to cut + flatter, but heavier.
- **Rear:** lift-up hatch on 2 gas struts (sheet on a 1/16"-wall tube frame) with a keyed latch. Tailgate
  stays and becomes your step/porch.
- **Side windows / gear doors** optional for v1. One side window = a second way out.
- Insulation optional (1" XPS foam between skins) — adds weight, worth it for cold trips.

## Step 4 — roof + lift

- Roof = shallow **tray**: 1" tube perimeter, ~5" tall so it closes over mattress + bedding.
  Top = **~1" honeycomb composite panel** (Rover uses 1.25"
  fiber-reinforced honeycomb polypropylene — light, stiff, walkable, lets light through). Room for **1-2 flexible solar panels**.
- **4 gas struts**, one at each corner, angled. Buy **adjustable (valve) struts** or size
  them after the roof is built and weighed — you want the roof to *just barely* stay down
  when closed and float up with a push.
- **4 over-center draw latches** hold it down for driving. Seal between roof and shell:
  bulb/D-seal.
- Test lift **without canvas first**.

## Step 5 — canvas

- Biggest single cost and the hardest to DIY well. Options: a local marine canvas / boat
  upholstery shop (they do this all day), or sew it yourself.
- Material: acrylic (Sunbrella-type) or poly-cotton canvas, zippered **mesh windows** on at
  least 3 sides with roll-down covers.
- Attach: bolt-rope / keder track on roof + shell top rails, or snap tape + bar.
- Canvas has to **fold inward** when the roof drops so it doesn't get pinched — elastic
  bungee inside the walls pulls it in. Try it with a cheap tarp mockup first.

## Step 6 — bed

- Two panels, ~40" x 54" each: **honeycomb composite panel** (same stuff as the roof) or
  an aluminum slat frame. Plywood is the cheap fallback, it's the heaviest option. Front panel fixed, **rear panel hinges forward** onto the front one.
- Mattress: 3-4" foam, cut in two to match the panels.

## Step 7 — interior + power

- **v1 power = the Jackery** (1 kWh). Lights + fan + phones is nothing for it.
- Later: small LiFePO4 house battery charged by a DC-DC charger off the truck 12V, + roof
  solar. Careful: the truck's DC-DC is only 13.8V / 50A and the steering pump already eats
  a lot of it — don't hang big loads on it.
- **Roof fan** (MaxxFan-style) or at least cross-vent through the mesh. Canvas + 2 people =
  condensation.
- LED strip under the bed platform for the gear area.
- Future nerd stuff: "camp mode" on the dashboard / knob, camper lights + fan in HA.

## Layouts (toggle in the model: Design choices → Layout)

- **A · Bench** — driver bench (fridge slides out its back end), kitchen low on the passenger
  side, aisle between. The original.
- **B · Tower** (Further Fabrication-inspired) — passenger rear corner is a tall open galley
  tower: fridge on a slide at the bottom, counter at rail height with water dispenser + paper
  towels, shelf above, X-braced aluminum frame. Kitchen pullout moves to the driver side and
  slides out from *under* the bench (kitchen narrows to 17").
- **C · Dinette** — benches both sides facing each other: fridge under the driver bench,
  kitchen (17" wide) under the passenger bench, drop-down table between that becomes part of
  the lower bed.
- Kitchen style is a separate toggle: **2-stage** (more reach, fewer drawers) or **one box**.

## Kitchen — pullout, not inside

Decided: **pullout kitchen out the tailgate**, no sink inside the camper (cooking in canvas =
condensation + CO + fire right over a lithium pack; an inside sink = tanks + plumbing + weight).

Started from Sam Chou's 2-stage telescoping pullout, but switched to **one 13"-tall box** so
there's room for stacked drawers (in a 2-stage design everything under the stove is the tunnel
the second box slides into). ~47" long box, ~41" of it comes out past the tailgate on locking
full-extension slides (the first ~6" never leaves the bed). Truck → out:
- small top-access bin (the part that stays in the bed)
- **stove + flat-top: CFRERO foldable 2-burner propane** (~$60 on Amazon, 21" x 9" x 3.5" open,
  16,000 BTU total, griddle plate sold separately — one burner wears the griddle, one keeps
  the grate). Sits on a shelf over **2 stacked drawers**. Check whether the listed 21 x 9 x 3.5
  is open or folded when it shows up. (Alt: Coleman Classic 2-burner, 21.9 x 13.7 x 4.1, deeper.)
- the stove eats the old prep-counter spot, so **prep = a cutting board that sits over the
  sink** (lifts off onto the wing) + the fold-up wing
- **sink: generic 13" x 15" drop-in bar/RV sink** off Amazon (11 x 11 x 9" bowl, 3.5" drain;
  several brands, VCCUCINE etc.). Bowl bottom ends ~4" off the box floor, drain goes straight
  down through the bottom to a grey jug. Use a **folding RV faucet** so it lies flat when stowed.
- every drawer opens sideways toward the cook (curb side)
- **fold-up wing** on the aisle side for extra counter; **fold-down leg** at the far end
- stove top / counter end up ~42" off the ground. A bit tall (kitchen counters are ~36"),
  fine standing on the ground behind a lifted-ish truck; drop the box an inch if it bugs you.
- water from the bench tank. Stove fuel lives outside the camper box.

## Propane

- **Propane locker** in the front of the passenger wing: sealed from the inside, drilled vents
  out the bottom, outside access through the front side door. Holds ~4 x 1 lb bottles.
- A bottle only goes on the stove when cooking; it lives in the locker while driving.
- Never inside the camper air, never in the bulkhead slot next to the pack.

## Seating, water, shower, lower bed

- **One deck height: 16.8"** off the bed floor (just above the 16.6" rail). Bench seat, the
  battery-area deck and the lower-bed infill all sit at it, cushions on top → ~20" seat.
- **Bench** along the driver side, rear half. Seat deck runs out *over the bed rail* so it's
  ~18" deep without eating the aisle; back cushion reclines ~16° into the wing, with a lumbar
  roll. The driver-side wing shelf stops in front of it to make room.
- **Front zone = full-width cushioned deck** over the battery box (no cabinets). Middle panel
  sits on risers off the hold-down tubes; **each side is a hinged hatch** over the BMS /
  contactor / wiring space beside the box. Below the deck stays clear for battery service,
  reachable from inside (hatches) or outside (front side doors).
- **Lower bed**: infill boards (stored in the bulkhead slot) span the aisle + stowed kitchen
  at deck height, resting on the bench riser and the passenger wheel-well cubby top.
  ~76" long, ~59" wide at the head (tailgate end), full bed width at the feet. Sleep head to
  the tailgate with the rear top panel folded (~4' over you); feet go in the tunnel under the
  front top-bed half (~13-14" clearance).
- **Water tank hidden in the bench**: flat ~12 gal tank behind the wheel well. ~100 lb full —
  count it against payload, travel half-full if weight is tight.
- **Seat on the battery box**: box top + hold-downs is ~12" off the floor, so a 3-4" cushion
  makes a perfect seat height. Only works if the box sits under the part of the bed that folds
  open (rear half). If it's up against the cab it's under the fixed front bed half (~18"
  headroom) — **MEASURE** where it really is. Cushion must lift off for HV service access,
  and the load goes on the steel barrier/hold-down tubes, not the box lid.
- **Water fill**: locking gravity-fill inlet + tank vent on the driver-side lip just above the
  bed rail, hose drops straight into the bench tank. Drain valve at the tank's low corner.
- **Outdoor shower**: 12V pump off the bench tank → quick-connect port on the rear corner post
  → hose + head that hangs from a hook on the roof's side lip (~7' up with the roof popped),
  driver side so it's away from the kitchen. Hot water later: a small portable on-demand
  heater, or just a solar bag. Privacy: a pop-up shower tent or a curtain on the roof lip.
- **Kitchen stays on the pullout**: stove in stage 1, sink in stage 2 (see above), fed from
  the same bench tank.

## Storage (tools!)

Rough volumes from the model (~19 cu ft total after the lower-bed changes, estimates):
- **Bulkhead slot** (between cab wall + battery box, full height): shovel, jack, levels,
  recovery boards. Reached from above by lifting the front mattress. ~7 cu ft
- ~~Tool towers~~ dropped — that space is the battery-area deck + service hatches now.
  Heavy tools go in the bulkhead slot + under the bench instead.
- **Wing shelves** inside the bump-outs, **2 levels** with dividers + an aluminum lip so stuff
  doesn't slide out, reached from outside through the awning doors. Light stuff. ~9 cu ft
- **Passenger wheel well:** a small shelf on top of the well + a cubby with 1 shelf behind it,
  open toward the kitchen box (reach in once the kitchen is out). ~1.5-2 cu ft
- **Under the bench**: seat lifts, space in front of the water tank. ~2 cu ft
- **Kitchen:** tray under lift-out lid A (stage 1) + 2 stacked side-pull drawers in stage 2 that open toward the cook (curb side). They start 8" in because ~7" of stage 2 stays inside stage 1 for the slides even when fully out.
- If the battery box isn't a seat, the space on top of it under the bed is another ~9 cu ft.
- L-track along the shell posts + top rail for strapping bins anywhere.

**Weight:** tools are the heaviest thing going in here. Heavy = low + forward (bulkhead slot,
tool towers — next to the pack, ahead of the rear axle). Wings are high + outboard → light
stuff only or it'll make the lean + body roll worse. Weigh the loaded truck again once it's
packed.

## Sleeping over the HV pack — safety

- **Smoke + CO detector** inside. Non-negotiable.
- A **fire barrier** between the battery box and the living space (thin steel sheet over the
  box, or a steel under-bed floor). Aluminum melts way before a lithium fire is done.
- **Two ways out**: rear hatch opens from inside, plus a side window or big canvas zip.
- Don't sleep in it **while charging** until it's been charged a bunch unattended with no
  drama. BMS + cells aren't on CAN yet so we're blind to the weakest cell — the MCU serial
  integration (see the ev-conversion notes) should probably land before overnight charging.
- Keep the battery box vented, don't seal it into the camper air.
- **HV disconnect** must stay reachable without unloading gear.

## Rough weight budget (estimates, check against the real build)

| part | lb |
|---|---|
| shell frame (tube, mixed 1/8 + 1/16 wall) | 45-60 |
| 0.040" sheet skin + hatch | 35-50 |
| roof tray + honeycomb top | 25-35 |
| canvas | 20-30 |
| struts, latches, hardware | 15-20 |
| honeycomb bed panels + mattress | 30-40 |
| **total** | **~170-235** |

Weigh every part as it's built and keep a running total here — easy to creep past 300.

## Open questions

- [ ] Everything in the Step 0 table
- [ ] Crossbars: what they're welded to, and can the shell bolt to them?
- [ ] Solar on the roof in v1, or later?
- [ ] Insulate for cold camping, or summer-only v1?
- [ ] Rear hatch vs. swing door?
