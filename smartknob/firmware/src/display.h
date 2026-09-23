// Round GC9A01 240x240 screen. Draws whatever screen the host last sent, with
// the highlight following the knob position locally (no round trip per click).
#pragma once
#include <Arduino.h>

void display_begin();                        // init panel + start the draw task on core 0
bool display_command(const String &line);    // "m ..." / "v ..." / "i ..." / "x ..." -> true if handled
void display_position(int32_t pos);          // knob position, 0-based like the firmware's
bool display_touch_down();                   // finger on the middle of the screen (= the knob's "button")
void display_off();                          // backlight off + panel asleep (before powering down)
