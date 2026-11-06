// Native test of src/layout.cpp with the real fonts: every label (one per stdin line) must show
// IN FULL as the selected menu item, with every ink pixel of the whole screen inside the circle,
// at each visible radius (`c`) given on the command line. Run via test/run_layout_test.sh.
#include <math.h>
#include <stdio.h>

#include <iostream>
#include <string>
#include <vector>

#include "../src/fonts/FreeSans9pt7b.h"
#include "../src/fonts/FreeSansBold12pt7b.h"
#include "../src/fonts/FreeSansBold18pt7b.h"
#include "../src/fonts/FreeSansBold24pt7b.h"
#include "../src/layout.h"

// Arduino_GFX getTextBounds for a GFXfont, at cursor (0, 0)
static Box measure(const std::string &s, const GFXfont *f) {
  int minx = 1 << 30, miny = 1 << 30, maxx = -(1 << 30), maxy = -(1 << 30), cx = 0;
  for (unsigned char c : s) {
    if (c < f->first || c > f->last) continue;
    const GFXglyph &g = f->glyph[c - f->first];
    if (g.width && g.height) {
      minx = std::min(minx, cx + g.xOffset), maxx = std::max(maxx, cx + g.xOffset + g.width - 1);
      miny = std::min(miny, (int)g.yOffset), maxy = std::max(maxy, g.yOffset + g.height - 1);
    }
    cx += g.xAdvance;
  }
  Box b;
  if (maxx < minx) return b;
  b.x1 = minx, b.y1 = miny, b.w = maxx - minx + 1, b.h = maxy - miny + 1;
  return b;
}

// independent check: walk the glyph bitmaps and test every lit pixel's corners against the circle
static int pixelsOutside(const Placed &p, int r) {
  int bad = 0, cx = p.x;
  const GFXfont *f = p.font;
  for (unsigned char c : p.text) {
    if (c < f->first || c > f->last) continue;
    const GFXglyph &g = f->glyph[c - f->first];
    int bit = 0;
    for (int yy = 0; yy < g.height; yy++)
      for (int xx = 0; xx < g.width; xx++, bit++) {
        if (!(f->bitmap[g.bitmapOffset + bit / 8] & (0x80 >> (bit % 8)))) continue;
        float px = cx + g.xOffset + xx, py = p.baseline + g.yOffset + yy;
        float dx = fabsf(px - 119.5f) + 0.5f, dy = fabsf(py - 119.5f) + 0.5f;
        if (dx * dx + dy * dy > (float)r * r) bad++;
      }
    cx += g.xAdvance;
  }
  return bad;
}

static const char *fontName(const GFXfont *f) {
  return f == &FreeSansBold24pt7b ? "B24" : f == &FreeSansBold18pt7b ? "B18" : f == &FreeSansBold12pt7b ? "B12" : "S9";
}

int main(int argc, char **argv) {
  std::vector<int> radii;
  for (int i = 1; i < argc; i++) radii.push_back(atoi(argv[i]));
  std::vector<std::string> labels;
  for (std::string l; std::getline(std::cin, l);) if (!l.empty()) labels.push_back(l);
  if (labels.empty() || radii.empty()) {
    fprintf(stderr, "no labels or no radius: nothing checked\n");
    return 2;
  }
  MenuFonts fonts{{&FreeSansBold24pt7b, &FreeSansBold18pt7b, &FreeSansBold12pt7b, &FreeSans9pt7b}, &FreeSans9pt7b};
  const std::string longest = "Bookmark this moment", status = "triple-tap again to close session";
  int failures = 0;
  for (int vis : radii) {
    int r = vis - 9;   // display.cpp drawMenu: text keeps clear of the position arc at the edge
    for (const std::string &label : labels) {
      // worst case around it: long neighbours, a title, a status line, status marks on all three
      MenuLayout L = layoutMenu("Settings", &longest, label, &longest, status, r, fonts, 15, 20, 15, measure);
      std::string shown;
      int outside = 0, lines = L.selected.size();
      for (const Placed &p : L.selected) {
        shown += (shown.empty() ? "" : " ") + p.text;
        outside += pixelsOutside(p, r);
      }
      std::vector<const Placed *> rows;
      if (L.has_title) rows.push_back(&L.title);
      if (L.has_prev) rows.push_back(&L.prev);
      for (const Placed &p : L.selected) rows.push_back(&p);
      if (L.has_next) rows.push_back(&L.next);
      if (L.has_status) rows.push_back(&L.status);
      bool overlap = false;
      for (size_t k = 1; k < rows.size(); k++) overlap |= rows[k]->top <= rows[k - 1]->bottom;
      for (const Placed *p : rows) outside += pixelsOutside(*p, r);
      bool ok = shown == label && outside == 0 && !overlap;
      if (!ok) failures++;
      printf("%s c=%d %-24s %s x%d  shown=\"%s\"%s%s%s\n", ok ? "PASS" : "FAIL", vis, label.c_str(),
             lines ? fontName(L.selected[0].font) : "-", lines, shown.c_str(), outside ? " OUTSIDE" : "",
             overlap ? " OVERLAP" : "", L.has_status ? "" : " (no status)");
    }
  }
  printf("%d failure(s)\n", failures);
  return failures ? 1 : 0;
}
