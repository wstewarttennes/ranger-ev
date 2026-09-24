// Screen commands (tab-separated, from the dashboard's serial bridge):
//   m <title>\t<item>\t<item>...   menu / list: highlight = position
//   v <title>\t<min>\t<max>        slider: value = min + position, arc gauge
//   i <title>\t<text>              info text
//   x <status>                     status line at the bottom ("x" alone clears it)
//   r <0-3>                        rotate the screen 0/90/180/270° to match how the knob is mounted
//   l <0-100>                      backlight brightness %
#include "display.h"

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
  if (c != 'm' && c != 'v' && c != 'i' && c != 'x' && c != 'r' && c != 'l') return false;
  if (line.length() > 1 && line[1] != ' ') return false;
  String rest = line.length() > 2 ? line.substring(2) : "";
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
    screen.kind = c;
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

static uint16_t textWidth(const String &s, const GFXfont *f) {
  int16_t x1, y1;
  uint16_t w, h;
  gfx->setFont(f);
  gfx->getTextBounds(s.c_str(), 0, 0, &x1, &y1, &w, &h);
  return w;
}

// biggest font that fits `max_w`; falls back to the smallest and lets it clip
static const GFXfont *fit(const String &s, uint16_t max_w, std::initializer_list<const GFXfont *> fonts) {
  const GFXfont *last = nullptr;
  for (const GFXfont *f : fonts) {
    last = f;
    if (textWidth(s, f) <= max_w) return f;
  }
  return last;
}

static void centered(const String &s, int16_t baseline, const GFXfont *f, uint16_t color) {
  int16_t x1, y1;
  uint16_t w, h;
  gfx->setFont(f);
  gfx->getTextBounds(s.c_str(), 0, 0, &x1, &y1, &w, &h);
  gfx->setTextColor(color);
  gfx->setCursor(120 - (int16_t)w / 2 - x1, baseline);
  gfx->print(s);
}

// Agent status rides in front of a menu item: \x02 + d (done: green dot), b (blocked, waiting
// on you: red dot), w (working: spinner).
static char markOf(const String &s) { return (s.length() > 1 && s[0] == '\x02') ? s[1] : 0; }
static String labelOf(const String &s) { return markOf(s) ? s.substring(2) : s; }

static void markedItem(const String &item, int16_t baseline, uint16_t max_w,
                       std::initializer_list<const GFXfont *> fonts, uint16_t color) {
  char m = markOf(item);
  String t = labelOf(item);
  const GFXfont *f = fit(t, m ? max_w - 20 : max_w, fonts);
  int16_t x1, y1;
  uint16_t w, h;
  gfx->setFont(f);
  gfx->getTextBounds(t.c_str(), 0, 0, &x1, &y1, &w, &h);
  int16_t r = m ? max(4, (int)h / 4) : 0, gap = m ? 7 : 0;
  int16_t x = 120 - ((int16_t)w + 2 * r + gap) / 2;
  if (m) {
    int16_t cx = x + r, cy = baseline + y1 + (int16_t)h / 2;
    if (m == 'd') gfx->fillCircle(cx, cy, r, C_DONE);
    else if (m == 'b') gfx->fillCircle(cx, cy, r, C_BLOCKED);
    else if (m == 'w') {
      float a = (millis() / 3) % 360;
      gfx->fillArc(cx, cy, r + 1, r - 2, a, a + 260, C_ACCENT);
      animating = true;
    }
  }
  gfx->setTextColor(color);
  gfx->setCursor(x + 2 * r + gap - x1, baseline);
  gfx->print(t);
}

static void drawMenu(const Screen &s, int32_t pos) {
  centered(s.title, 50, &FreeSans9pt7b, C_MUTED);
  int32_t n = s.items.size();
  if (n == 0) {
    centered("nothing here", 128, &FreeSansBold12pt7b, C_MUTED);
    return;
  }
  pos = constrain(pos, 0, n - 1);
  if (pos > 0) markedItem(s.items[pos - 1], 92, 170, {&FreeSans9pt7b}, C_DIM);
  markedItem(s.items[pos], 134, 200, {&FreeSansBold18pt7b, &FreeSansBold12pt7b, &FreeSans9pt7b}, C_TEXT);
  if (pos < n - 1) markedItem(s.items[pos + 1], 176, 170, {&FreeSans9pt7b}, C_DIM);
  // where you are in the list: a short arc on the right edge with a marker
  if (n > 1) {
    const float span = 40, a0 = -span;
    gfx->fillArc(120, 120, 112, 116, a0, span, C_DIM);
    float a = a0 + 2 * span * pos / (n - 1);
    gfx->fillArc(120, 120, 109, 119, a - 4, a + 4, C_ACCENT);
  }
}

static void drawSlider(const Screen &s, int32_t pos) {
  int32_t value = constrain(s.min + pos, s.min, s.max);
  float frac = s.max > s.min ? float(value - s.min) / float(s.max - s.min) : 0;
  const float start = 135, sweep = 270;  // gap at the bottom
  gfx->fillArc(120, 120, 104, 116, start, start + sweep, C_DIM);
  if (frac > 0) gfx->fillArc(120, 120, 104, 116, start, start + sweep * frac, C_ACCENT);
  centered(s.title, 84, &FreeSans9pt7b, C_MUTED);
  centered(String(value), 146, &FreeSansBold24pt7b, C_TEXT);
}

static void drawInfo(const Screen &s) {
  centered(s.title, 70, &FreeSans9pt7b, C_MUTED);
  // word-wrap into lines that fit the circle
  std::vector<String> lines;
  String line;
  for (const String &word : split(s.info, ' ')) {
    String tryLine = line.length() ? line + " " + word : word;
    if (line.length() && textWidth(tryLine, &FreeSansBold12pt7b) > 190) {
      lines.push_back(line);
      line = word;
    } else {
      line = tryLine;
    }
  }
  if (line.length()) lines.push_back(line);
  int16_t y = 128 - (int16_t(lines.size()) - 1) * 14;
  for (const String &l : lines) {
    centered(l, y, &FreeSansBold12pt7b, C_TEXT);
    y += 28;
  }
}

static void draw(const Screen &s, int32_t pos) {
  if (applied_rotation != rotation) {
    applied_rotation = rotation;
    gfx->setRotation(applied_rotation);
  }
  gfx->fillScreen(0);
  animating = false;   // set again by a spinner if one gets drawn
  switch (s.kind) {
    case 'm': drawMenu(s, pos); break;
    case 'v': drawSlider(s, pos); break;
    default: drawInfo(s); break;
  }
  if (s.status.length()) centered(s.status, 208, fit(s.status, 150, {&FreeSans9pt7b}), C_STATUS);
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
