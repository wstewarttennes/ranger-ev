// Screen commands (tab-separated, from the dashboard's serial bridge):
//   m <title>\t<item>\t<item>...   menu / list: highlight = position
//   v <title>\t<min>\t<max>        slider: value = min + position, arc gauge
//   i <title>\t<text>              info text
//   x <status>                     status line at the bottom ("x" alone clears it)
//   r <0-3>                        rotate the screen 0/90/180/270° to match how the knob is mounted
//   l <0-100>                      backlight brightness %
//   c <px>                         visible radius: how much of the round panel the knob's housing
//                                  shows. All text stays inside it (see layout.h). Default below.
//   g                              ring test screen: rings every 5px from r=80, numbered, to find `c`
#include "display.h"
#include "layout.h"

#include <Arduino_GFX_Library.h>
#include <Wire.h>
#include <vector>

#include "fonts/FreeSans9pt7b.h"
#include "fonts/FreeSansBold12pt7b.h"
#include "fonts/FreeSansBold18pt7b.h"
#include "fonts/FreeSansBold24pt7b.h"

// pins, from the Display_V1.2 / Main_V1.5 schematics + stock firmware
#define TFT_DC 14
#define TFT_CS 10
#define TFT_SCK 11
#define TFT_MOSI 12
#define TFT_RST 9
#define TFT_BL 13
#define BL_CHANNEL 7   // LEDC channel for the backlight PWM (SimpleFOC's 3PWM uses MCPWM on the S3)
#define TOUCH_SDA 6    // CST816S touch panel, I2C 0x15
#define TOUCH_SCL 8
#define TOUCH_ADDR 0x15
// only the middle of the screen counts as a press (same as Makerfabs' stock firmware), so
// fingers gripping the edge of the knob while turning don't click
#define TOUCH_RADIUS 70

static Arduino_DataBus *bus = new Arduino_ESP32SPI(TFT_DC, TFT_CS, TFT_SCK, TFT_MOSI, GFX_NOT_DEFINED, FSPI);
static Arduino_GFX *panel = new Arduino_GC9A01(bus, TFT_RST, 0, true /* IPS */);
static Arduino_Canvas *gfx = new Arduino_Canvas(240, 240, panel);  // draw off-screen, flush once = no flicker

struct Screen {
  char kind = 'i';
  String title = "ranger";
  std::vector<String> items;
  int32_t min = 0, max = 0;
  String info = "waiting for dashboard";
  String status;
};

static Screen screen;
static int32_t position = 0;
static SemaphoreHandle_t mtx;
static volatile bool dirty = true;
static volatile uint8_t rotation = 0, applied_rotation = 0;
static volatile bool touch_down = false;
// the housing hides the panel's outer ring: "Recalibrate knob" reaching r=98 got cut (2026-11-06)
static int16_t visible_r = 96;
static const int16_t VISIBLE_R_MIN = 60, VISIBLE_R_MAX = 120;

bool display_touch_down() { return touch_down; }

static bool readTouch() {
  Wire.beginTransmission(TOUCH_ADDR);
  Wire.write(0x02);   // finger count, then X/Y
  if (Wire.endTransmission(true) != 0) return false;
  uint8_t d[5];
  if (Wire.requestFrom(TOUCH_ADDR, 5) != 5) return false;
  for (auto &b : d) b = Wire.read();
  if (d[0] == 0) return false;
  int x = ((d[1] & 0x0f) << 8) | d[2], y = ((d[3] & 0x0f) << 8) | d[4];
  int dx = x - 120, dy = y - 120;
  return dx * dx + dy * dy <= TOUCH_RADIUS * TOUCH_RADIUS;
}

static uint16_t C_TEXT, C_MUTED, C_DIM, C_ACCENT, C_STATUS, C_DONE, C_BLOCKED;
static volatile bool animating = false;   // a "working" spinner is on screen: keep redrawing

static std::vector<String> split(const String &s, char sep) {
  std::vector<String> out;
  int start = 0;
  while (true) {
    int i = s.indexOf(sep, start);
    if (i < 0) { out.push_back(s.substring(start)); break; }
    out.push_back(s.substring(start, i));
    start = i + 1;
  }
  return out;
}

bool display_command(const String &line) {
  char c = line.length() ? line[0] : 0;
  if (c != 'm' && c != 'v' && c != 'i' && c != 'x' && c != 'r' && c != 'l' && c != 'c' && c != 'g') return false;
  if (line.length() > 1 && line[1] != ' ') return false;
  String rest = line.length() > 2 ? line.substring(2) : "";
  if (c == 'c') {
    visible_r = constrain(rest.toInt(), VISIBLE_R_MIN, VISIBLE_R_MAX);
    dirty = true;
    return true;
  }
  if (c == 'l') {
    int pct = constrain(rest.toInt(), 0, 100);
    ledcWrite(BL_CHANNEL, map(pct, 0, 100, 0, 255));
    return true;
  }
  if (c == 'r') {
    rotation = constrain(rest.toInt(), 0, 3);   // applied by the draw task (it owns the canvas)
    dirty = true;
    return true;
  }
  xSemaphoreTake(mtx, portMAX_DELAY);
  if (c == 'x') {
    screen.status = rest;
  } else {
    std::vector<String> parts = split(rest, '\t');
    screen.kind = c;   // 'g' (ring test) uses none of the rest
    screen.title = parts[0];
    screen.items.clear();
    if (c == 'm') {
      screen.items.assign(parts.begin() + 1, parts.end());
    } else if (c == 'v') {
      screen.min = parts.size() > 1 ? parts[1].toInt() : 0;
      screen.max = parts.size() > 2 ? parts[2].toInt() : 0;
    } else {
      screen.info = parts.size() > 1 ? parts[1] : "";
    }
  }
  xSemaphoreGive(mtx);
  dirty = true;
  return true;
}

void display_position(int32_t pos) {
  position = pos;
  dirty = true;
}

// ---- drawing ----

static Box measure(const std::string &s, const GFXfont *f) {
  int16_t x1, y1;
  uint16_t w, h;
  gfx->setFont(f);
  gfx->getTextBounds(s.c_str(), 0, 0, &x1, &y1, &w, &h);
  Box b;
  b.x1 = x1, b.y1 = y1, b.w = w, b.h = h;
  return b;
}

static void print(const Placed &p, uint16_t color) {
  gfx->setFont(p.font);
  gfx->setTextColor(color);
  gfx->setCursor(p.x, p.baseline);
  gfx->print(p.text.c_str());
}

// Agent status rides in front of a menu item: \x02 + d (done: green dot), b (blocked, waiting
// on you: red dot), w (working: spinner). It's drawn in the `lead` px the layout left for it.
static char markOf(const String &s) { return (s.length() > 1 && s[0] == '\x02') ? s[1] : 0; }
static std::string labelOf(const String &s) { return (markOf(s) ? s.substring(2) : s).c_str(); }
static const int16_t LEAD_SMALL = 15, LEAD_BIG = 20;   // mark diameter + gap

static void drawMark(char m, const Placed &p, int16_t lead) {
  if (!m) return;
  // r + 1: the spinner's arc is 1px bigger than the dots, keep it inside the lead too
  int16_t r = (lead - 7) / 2 - 1, cx = p.ink_left + r + 1, cy = (p.top + p.bottom) / 2;
  if (m == 'd') gfx->fillCircle(cx, cy, r, C_DONE);
  else if (m == 'b') gfx->fillCircle(cx, cy, r, C_BLOCKED);
  else if (m == 'w') {
    float a = (millis() / 3) % 360;
    gfx->fillArc(cx, cy, r + 1, r - 2, a, a + 260, C_ACCENT);
    animating = true;
  }
}

static void drawStatus(const Screen &s, int16_t below) {
  Placed p;
  if (s.status.length() && placeLine(s.status.c_str(), &FreeSans9pt7b, max<int16_t>(below, 196), visible_r - 2, 0, measure, p))
    print(p, C_STATUS);
}

static void drawMenu(const Screen &s, int32_t pos) {
  int32_t n = s.items.size();
  bool arc = n > 1;
  // the "where you are" arc rides just inside the visible edge; text keeps clear of it
  int16_t r = visible_r - (arc ? 9 : 2);
  if (n == 0) {
    Placed p;
    if (placeLine(s.title.c_str(), &FreeSans9pt7b, 90, r, 0, measure, p)) print(p, C_MUTED);
    if (placeLine("nothing here", &FreeSansBold12pt7b, 128, r, 0, measure, p)) print(p, C_MUTED);
    drawStatus(s, 0);
    return;
  }
  pos = constrain(pos, 0, n - 1);
  const String *prev = pos > 0 ? &s.items[pos - 1] : nullptr, *next = pos < n - 1 ? &s.items[pos + 1] : nullptr;
  std::string prev_t = prev ? labelOf(*prev) : "", next_t = next ? labelOf(*next) : "";
  char pm = prev ? markOf(*prev) : 0, sm = markOf(s.items[pos]), nm = next ? markOf(*next) : 0;
  static const MenuFonts fonts{{&FreeSansBold24pt7b, &FreeSansBold18pt7b, &FreeSansBold12pt7b, &FreeSans9pt7b},
                               &FreeSans9pt7b};
  MenuLayout L = layoutMenu(s.title.c_str(), prev ? &prev_t : nullptr, labelOf(s.items[pos]),
                            next ? &next_t : nullptr, s.status.c_str(), r, fonts, pm ? LEAD_SMALL : 0,
                            sm ? LEAD_BIG : 0, nm ? LEAD_SMALL : 0, measure);
  if (L.has_title) print(L.title, C_MUTED);
  if (L.has_prev) { drawMark(pm, L.prev, LEAD_SMALL); print(L.prev, C_DIM); }
  for (size_t k = 0; k < L.selected.size(); k++) {
    if (k == 0) drawMark(sm, L.selected[0], LEAD_BIG);
    print(L.selected[k], C_TEXT);
  }
  if (L.has_next) { drawMark(nm, L.next, LEAD_SMALL); print(L.next, C_DIM); }
  if (L.has_status) print(L.status, C_STATUS);
  if (arc) {
    const float span = 40, a0 = -span;
    gfx->fillArc(120, 120, visible_r - 5, visible_r - 3, a0, span, C_DIM);
    float a = a0 + 2 * span * pos / (n - 1);
    gfx->fillArc(120, 120, visible_r - 7, visible_r - 1, a - 4, a + 4, C_ACCENT);
  }
}

static void drawSlider(const Screen &s, int32_t pos) {
  int32_t value = constrain(s.min + pos, s.min, s.max);
  float frac = s.max > s.min ? float(value - s.min) / float(s.max - s.min) : 0;
  const float start = 135, sweep = 270;  // gap at the bottom
  int16_t outer = visible_r - 1, inner = visible_r - 11;
  gfx->fillArc(120, 120, outer, inner, start, start + sweep, C_DIM);
  if (frac > 0) gfx->fillArc(120, 120, outer, inner, start, start + sweep * frac, C_ACCENT);
  Placed p;
  if (placeLine(s.title.c_str(), &FreeSans9pt7b, 88, inner - 4, 0, measure, p)) print(p, C_MUTED);
  std::vector<Placed> v = layoutBlock(String(value).c_str(), 128, inner - 4,
                                      {&FreeSansBold24pt7b, &FreeSansBold18pt7b}, 1, 0, measure);
  for (const Placed &l : v) print(l, C_TEXT);
  drawStatus(s, 0);
}

static void drawInfo(const Screen &s) {
  int16_t r = visible_r - 2;
  std::vector<Placed> lines = layoutBlock(s.info.c_str(), 128, r, {&FreeSansBold12pt7b, &FreeSans9pt7b}, 4, 0, measure);
  int16_t top = lines.empty() ? 128 : lines.front().top, bottom = lines.empty() ? 128 : lines.back().bottom;
  Placed p;
  if (placeLine(s.title.c_str(), &FreeSans9pt7b, min<int16_t>(top - 12, 72), r, 0, measure, p)) print(p, C_MUTED);
  for (const Placed &l : lines) print(l, C_TEXT);
  drawStatus(s, bottom + 22);
}

// rings every 5px from r=80 to the panel edge; the numbered ones are 80/90/100/110. The last
// ring you can see all the way round = the `c` to send.
static void drawRings() {
  for (int16_t r = 80; r <= 120; r += 5) gfx->drawCircle(120, 120, r - 1, r % 10 ? C_DIM : C_ACCENT);
  gfx->setFont(&FreeSans9pt7b);
  gfx->setTextColor(C_TEXT);
  for (int16_t r = 80; r <= 110; r += 10) {
    gfx->setCursor(120 - 9, 120 - r + 14);
    gfx->print(r);
  }
  gfx->setCursor(120 - 40, 125);
  gfx->print("now c=");
  gfx->print(visible_r);
}

static void draw(const Screen &s, int32_t pos) {
  if (applied_rotation != rotation) {
    applied_rotation = rotation;
    gfx->setRotation(applied_rotation);
  }
  gfx->fillScreen(0);
  animating = false;   // set again by a spinner if one gets drawn
  switch (s.kind) {
    case 'm': drawMenu(s, pos); break;   // draws its own status line (it may take the next item's row)
    case 'v': drawSlider(s, pos); break;
    case 'g': drawRings(); break;
    default: drawInfo(s); break;
  }
  gfx->flush();
}

static void displayTask(void *) {
  for (;;) {
    touch_down = readTouch();
    static uint32_t last_anim = 0;
    if (animating && millis() - last_anim > 50) {   // spin the "working" ring
      last_anim = millis();
      dirty = true;
    }
    if (dirty) {
      dirty = false;
      xSemaphoreTake(mtx, portMAX_DELAY);
      Screen s = screen;
      xSemaphoreGive(mtx);
      draw(s, position);
    }
    touch_down = readTouch();
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

void display_off() {
  if (mtx) xSemaphoreTake(mtx, portMAX_DELAY);   // keep the draw task off the bus from here on
  ledcWrite(BL_CHANNEL, 0);
  panel->displayOff();
}

void display_begin() {
  mtx = xSemaphoreCreateMutex();
  gfx->begin(40000000);
  C_TEXT = gfx->color565(0xe8, 0xe8, 0xf0);
  C_MUTED = gfx->color565(0x88, 0x88, 0xaa);
  C_DIM = gfx->color565(0x3a, 0x3a, 0x50);
  C_ACCENT = gfx->color565(0x44, 0x8a, 0xff);
  C_STATUS = gfx->color565(0xff, 0x91, 0x00);
  C_DONE = gfx->color565(0x00, 0xe6, 0x76);
  C_BLOCKED = gfx->color565(0xff, 0x3b, 0x3b);
  gfx->fillScreen(0);
  gfx->flush();
  ledcSetup(BL_CHANNEL, 5000, 8);
  ledcAttachPin(TFT_BL, BL_CHANNEL);
  ledcWrite(BL_CHANNEL, 255);
  Wire.begin(TOUCH_SDA, TOUCH_SCL, 400000);
  const uint8_t no_auto_sleep[] = {0xFE, 0x01};   // CST816S naps when idle and misses the start of a tap
  Wire.beginTransmission(TOUCH_ADDR);
  Wire.write(no_auto_sleep, 2);
  Wire.endTransmission(true);
  // core 0: the motor loop owns core 1, a ~20ms flush there would make the detents stutter
  xTaskCreatePinnedToCore(displayTask, "display", 8192, nullptr, 1, nullptr, 0);
}
