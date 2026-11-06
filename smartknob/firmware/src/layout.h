// Text layout for the round screen, kept free of Arduino so it also builds natively for the
// layout test (test/layout_test.cpp): every line it places has all of its ink inside a circle
// of radius `r` around the middle of the 240x240 panel. The knob's housing hides the outer ring
// of the panel, so `r` comes from the visible radius (`c <px>`), not the panel's 120.
#pragma once
#include <stdint.h>

#include <string>
#include <vector>

#include <gfxfont.h>   // GFXfont (Arduino_GFX; test/stub has a copy for the native build)

struct Box {   // ink bounds of a string drawn at (0, 0), like Arduino_GFX getTextBounds
  int16_t x1 = 0, y1 = 0;
  uint16_t w = 0, h = 0;
};
typedef Box (*MeasureFn)(const std::string &, const GFXfont *);

struct Placed {
  std::string text;
  const GFXfont *font = nullptr;
  int16_t x = 0;          // cursor x to print `text` at (mark, if any, goes in the `lead` px before the ink)
  int16_t baseline = 0;
  int16_t ink_left = 0;   // left edge of the line's ink, mark included
  int16_t top = 0, bottom = 0;   // ink rows, inclusive
};

// Does the rectangle (inclusive pixel rows/cols) sit inside the circle of radius r?
bool insideCircle(int16_t left, int16_t top, int16_t right, int16_t bottom, int16_t r);

// Widest centered line that fits at rows [top, bottom].
int16_t chordWidth(int16_t top, int16_t bottom, int16_t r);

// One centered line at `baseline`, shortened with "..." until it fits (lead = px reserved
// before the text for a status mark). false = not even "..." fits there.
bool placeLine(const std::string &text, const GFXfont *font, int16_t baseline, int16_t r, int16_t lead,
               MeasureFn measure, Placed &out);

// `text` as a block of up to `max_lines` centered lines around row `center_y`: the biggest font
// in `fonts` (biggest first) that fits whole, words wrapped; if none does, the last font with the
// last line shortened with "...". `lead` px are reserved before the first line (a status mark).
std::vector<Placed> layoutBlock(const std::string &text, int16_t center_y, int16_t r,
                                const std::vector<const GFXfont *> &fonts, int max_lines, int16_t lead,
                                MeasureFn measure);

// A menu screen: the selected item big in the middle (up to 2 lines), the items before/after it
// small above/below, the menu's title on top, the status line below. Anything that can't fit
// inside the circle is shortened, and dropped if even "..." won't fit (title first; the status
// takes the next item's row if it has to). prev/next null = none. lead = px for a status mark.
struct MenuFonts {
  std::vector<const GFXfont *> selected;   // biggest first
  const GFXfont *small;
};
struct MenuLayout {
  std::vector<Placed> selected;
  bool has_title = false, has_prev = false, has_next = false, has_status = false;
  Placed title, prev, next, status;
};
MenuLayout layoutMenu(const std::string &title, const std::string *prev, const std::string &selected,
                      const std::string *next, const std::string &status, int16_t r, const MenuFonts &fonts,
                      int16_t prev_lead, int16_t sel_lead, int16_t next_lead, MeasureFn measure);
