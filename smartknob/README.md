# SmartKnob

Makerfabs MaTouch SmartKnob (ESP32-S3, GC9A01 round screen, BLDC haptics) as the
Ranger's physical control. The knob is dumb: the dashboard owns the menu
(`ranger-dashboard/src/knob/menu.yaml`) and tells the knob what to draw and how
each screen should feel.

## Firmware

`firmware/` is a PlatformIO project (SimpleFOC haptics + Arduino_GFX screen).

    pip install platformio
    cd firmware && pio run -t upload

Uploads auto-reset over native USB. Stop the dashboard first — it holds the serial port.

Line protocol @115200 is documented at the top of `firmware/src/main.cpp` and
`firmware/src/display.cpp`.

## Restoring the stock Makerfabs firmware

A full 16MB flash dump taken before the first reflash lives at
`backup/matouch_knob_stock_16MB.bin` (local only, not in git;
sha256 `e646c4fcf96b8a2b10977562cc94902f3d0ba030cfc2175e6ca601eadb044693`).

    esptool --port <port> write-flash 0 backup/matouch_knob_stock_16MB.bin

The stock firmware's USB can't auto-reset into the bootloader: hold FLASH, tap RESET,
release FLASH.

## Gotchas

- Direction: SimpleFOC re-detects the sensor direction every boot, so rotation is
  folded through `FRAME = DIR * sensor_direction`. `DIR = 1` = clockwise counts up.
- End stops above `e 2` made the loop unstable and the motor spun itself.
- Click = tap the middle of the round screen (CST816S touch, center only), or the side button. There is no push-down.
