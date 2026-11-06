#include "layout.h"

#include <math.h>

static const float MID = 119.5f;   // middle of the 240x240 panel, in pixel coordinates
static const int16_t LINE_GAP = 4;

bool insideCircle(int16_t left, int16_t top, int16_t right, int16_t bottom, int16_t r) {
  // pixels are squares: measure to their outer corners
  float dx = fmaxf(MID - left, right - MID) + 0.5f;
  float dy = fmaxf(MID - top, bottom - MID) + 0.5f;
  return dx * dx + dy * dy <= (float)r * r;
}

int16_t chordWidth(int16_t top, int16_t bottom, int16_t r) {
  float dy = fmaxf(MID - top, bottom - MID) + 0.5f;
  if (dy >= r) return 0;
  int16_t w = (int16_t)floorf(2 * sqrtf((float)r * r - dy * dy)) - 1;
  return w > 0 ? w : 0;
}

struct Metrics {
  int16_t asc, desc;   // rows above / below the baseline that any line of this font may use
};

static Metrics metrics(const GFXfont *f, MeasureFn measure) {
  Box up = measure("H|(", f), down = measure("gjpqy,(", f);
  Metrics m;
  m.asc = -up.y1;
  m.desc = down.y1 + (int16_t)down.h - 1;
  if (m.desc < 0) m.desc = 0;
  return m;
}

static void rstrip(std::string &s) {
  while (!s.empty() && s.back() == ' ') s.pop_back();
}

// center `text` (plus `lead`) on row `baseline`; true if its real ink is inside the circle
static bool centerLine(const std::string &text, const GFXfont *font, int16_t baseline, int16_t r, int16_t lead,
                       MeasureFn measure, Placed &out) {
  Box b = measure(text, font);
  int16_t total = lead + (int16_t)b.w;
  int16_t ink_left = 120 - total / 2;
  out.text = text;
  out.font = font;
  out.baseline = baseline;
  out.ink_left = ink_left;
  out.x = ink_left + lead - b.x1;
  out.top = baseline + b.y1;
  out.bottom = baseline + b.y1 + (int16_t)b.h - 1;
  if (b.h == 0) out.top = out.bottom = baseline;
  return insideCircle(ink_left, out.top, ink_left + total - 1, out.bottom, r);
}

bool placeLine(const std::string &text, const GFXfont *font, int16_t baseline, int16_t r, int16_t lead,
               MeasureFn measure, Placed &out) {
  if (centerLine(text, font, baseline, r, lead, measure, out)) return true;
  std::string t = text;
  while (!t.empty()) {
    t.pop_back();
    rstrip(t);
    if (centerLine(t + "...", font, baseline, r, lead, measure, out)) return true;
  }
  return false;
}

static std::vector<std::string> words(const std::string &s) {
  std::vector<std::string> out;
  std::string w;
  for (char c : s) {
    if (c == ' ') {
      if (!w.empty()) out.push_back(w);
      w.clear();
    } else {
      w += c;
    }
  }
  if (!w.empty()) out.push_back(w);
  return out;
}

// Wrap `ws` into exactly the rows of `baselines`. strict: every word whole, nothing left over.
// Otherwise (last resort) an overlong word breaks mid-word and the last line takes the rest + "...".
static bool wrap(const std::vector<std::string> &ws, const std::vector<int16_t> &baselines, const GFXfont *font,
                 int16_t r, int16_t lead, bool strict, MeasureFn measure, std::vector<Placed> &out) {
  out.clear();
  size_t i = 0;
  std::string carry;   // the unplaced tail of a word broken on the previous line
  for (size_t li = 0; li < baselines.size(); li++) {
    int16_t ld = li == 0 ? lead : 0;
    bool last = li + 1 == baselines.size();
    std::string line;
    Placed p;
    if (!carry.empty()) {
      line = carry;
      carry.clear();
    }
    while (i < ws.size()) {
      std::string tryLine = line.empty() ? ws[i] : line + " " + ws[i];
      Placed tp;
      if (centerLine(tryLine, font, baselines[li], r, ld, measure, tp)) {
        line = tryLine;
        i++;
        continue;
      }
      if (line.empty() && !strict && !last) {
        // a single word too wide for the row: break it where it stops fitting
        std::string head = ws[i];
        while (head.size() > 1 && !centerLine(head, font, baselines[li], r, ld, measure, tp)) head.pop_back();
        line = head;
        carry = ws[i].substr(head.size());
        i++;
      }
      break;
    }
    if (last && !strict && (i < ws.size() || !carry.empty())) {
      std::string rest = line;
      for (; i < ws.size(); i++) rest += (rest.empty() ? "" : " ") + ws[i];
      if (!placeLine(rest, font, baselines[li], r, ld, measure, p)) return false;
      out.push_back(p);
      return true;
    }
    if (line.empty()) return false;
    if (!centerLine(line, font, baselines[li], r, ld, measure, p)) return false;
    out.push_back(p);
    if (i == ws.size() && carry.empty()) return true;   // done early: fewer lines than rows
  }
  return false;
}

std::vector<Placed> layoutBlock(const std::string &text, int16_t center_y, int16_t r,
                                const std::vector<const GFXfont *> &fonts, int max_lines, int16_t lead,
                                MeasureFn measure) {
  std::vector<std::string> ws = words(text);
  std::vector<Placed> out;
  if (ws.empty() || fonts.empty()) return out;
  for (size_t fi = 0; fi < fonts.size(); fi++) {
    const GFXfont *f = fonts[fi];
    Metrics m = metrics(f, measure);
    int16_t pitch = m.asc + m.desc + LINE_GAP;
    bool smallest = fi + 1 == fonts.size();
    for (int n = 1; n <= max_lines; n++) {
      // n rows centered on center_y
      int16_t height = n * (m.asc + m.desc + 1) + (n - 1) * LINE_GAP;
      int16_t first = center_y - height / 2 + m.asc;
      std::vector<int16_t> baselines;
      for (int k = 0; k < n; k++) baselines.push_back(first + k * pitch);
      if (wrap(ws, baselines, f, r, lead, true, measure, out)) {
        if ((int)out.size() == n) return out;
      }
      if (smallest && n == max_lines && wrap(ws, baselines, f, r, lead, false, measure, out)) return out;
    }
  }
  out.clear();
  return out;
}

MenuLayout layoutMenu(const std::string &title, const std::string *prev, const std::string &selected,
                      const std::string *next, const std::string &status, int16_t r, const MenuFonts &fonts,
                      int16_t prev_lead, int16_t sel_lead, int16_t next_lead, MeasureFn measure) {
  const int16_t GAP = 8;
  MenuLayout L;
  L.selected = layoutBlock(selected, 120, r, fonts.selected, 2, sel_lead, measure);
  int16_t top = 120, bottom = 120;
  if (!L.selected.empty()) {
    top = L.selected.front().top;
    bottom = L.selected.back().bottom;
  }
  Metrics m = metrics(fonts.small, measure);
  int16_t above = top;   // top row of what's drawn so far, going up
  if (prev && placeLine(*prev, fonts.small, top - GAP - m.desc - 1, r, prev_lead, measure, L.prev)) {
    L.has_prev = true;
    above = L.prev.top;
  }
  if (!title.empty() && placeLine(title, fonts.small, above - GAP - m.desc - 1, r, 0, measure, L.title)) L.has_title = true;
  int16_t row1 = bottom + GAP + m.asc + 1;
  if (next && placeLine(*next, fonts.small, row1, r, next_lead, measure, L.next)) L.has_next = true;
  if (!status.empty()) {
    if (L.has_next && placeLine(status, fonts.small, L.next.bottom + GAP + m.asc + 1, r, 0, measure, L.status)) {
      L.has_status = true;
    } else if (placeLine(status, fonts.small, row1, r, 0, measure, L.status)) {
      L.has_status = true;   // more useful than the next item
      L.has_next = false;
    }
  }
  return L;
}
