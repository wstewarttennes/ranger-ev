// Ranger knob firmware — hello world.
// Haptic detents (same FOC setup as the Makerfabs stock firmware) + a line protocol over USB serial.
//
// knob -> host:   "pos <n>"   "press"   "release"   "click" (released < 500ms)   "long" (held 500ms)
//                 (press = tap the middle of the screen, or the side button)
//                 "ok ..."   "err ..."
// clockwise = position goes up.
// host -> knob:   "w <deg>"   detent width in degrees
//                 "s <0-2>"   detent strength
//                 "n <count>" number of positions (0 = unbounded)
//                 "p <pos>"   set current position
//                 "e <0-2>"   end-stop strength (higher than ~2 goes unstable and spins itself)
//                 "b"         buzz (haptic click)
//                 "?"         alignment status -> "foc ok|fail ..." (no "ok" ack)
//                 "a [volts]" realign the motor now ("a 0.3" = too weak to turn it = a forced failure,
//                             for testing the retry); answers "foc ..." then "ok ready"
// knob -> host also: "foc ok|fail ..." after every alignment, "MOT: ..." (SimpleFOC's own notes)
//                 "m" / "v" / "i" / "x"  screen content, see display.cpp (not acked)
#include <Arduino.h>
#include <SPI.h>
#include <SimpleFOC.h>
#include <driver/gpio.h>
#include <esp_sleep.h>

#include "display.h"

// pins, from the Main_V1.5 schematic + stock firmware
#define PIN_MO1 17
#define PIN_MO2 16
#define PIN_MO3 15
#define PIN_ENC_SCK 2
#define PIN_ENC_MISO 1
#define PIN_ENC_CS 42
#define PIN_PUSH 5
#define PIN_POWER_HOLD 18

static SPIClass *enc_spi = nullptr;

float readEncoder() {
  enc_spi->beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_ENC_CS, LOW);
  uint16_t raw = enc_spi->transfer16(0);
  digitalWrite(PIN_ENC_CS, HIGH);
  enc_spi->endTransaction();
  return (float)(raw >> 2) * _2PI / 16384.0f;  // MT6701 SSI: 14-bit angle
}

void initEncoder() {
  enc_spi = new SPIClass(HSPI);
  enc_spi->begin(PIN_ENC_SCK, PIN_ENC_MISO, -1, PIN_ENC_CS);
  pinMode(PIN_ENC_CS, OUTPUT);
  digitalWrite(PIN_ENC_CS, HIGH);
}

BLDCMotor motor(7);
BLDCDriver3PWM driver(PIN_MO1, PIN_MO3, PIN_MO2);
GenericSensor sensor(readEncoder, initEncoder);

struct {
  int32_t num_positions = 0;  // 0 = unbounded
  int32_t position = 0;
  float width = radians(15);
  float strength = 1.0f;
  float endstop = 1.5f;
  float snap = 1.1f;
} cfg;

float detent_center = 0;
int32_t last_reported = INT32_MIN;
bool pressed = false;
bool long_sent = false;
bool edge_bumped = false;  // one bump per push into an end stop
uint32_t press_changed_at = 0;
const uint32_t LONG_PRESS_MS = 500;
const float DIR = 1;  // user-facing rotation sign: flip to -1 if clockwise counts the wrong way
// initFOC re-detects the sensor direction every boot and shaft_angle = sensor_direction * encoder,
// so fold it back out: FRAME * shaft_angle is always DIR * raw encoder angle, same every boot.
float FRAME = 1;

// Motor alignment (initFOC). If the rotor can't move during its ~2s sweep (a hand on the knob,
// the truck bumping it at startup), SimpleFOC gives up and disables the motor for good: position
// still reads, but there's no torque = no clicks. So every alignment is checked (initFOC's return
// + a short push that has to actually turn the knob the right way), reported, and retried.
struct {
  bool ok = false;
  uint32_t tries = 0;        // alignments since boot
  uint32_t failed_tries = 0; // in a row
  float moved_deg = 0;       // how far the self-check push turned it (+ = the right way)
  const char *why = "not yet";
  uint32_t retry_at = 0;
} foc;
const float CHECK_VOLTS = 2.0f;
const float CHECK_MIN_DEG = 1.0f;   // a good alignment turns it several degrees; see "foc" lines
bool align(float align_volts = DEF_VOLTAGE_SENSOR_ALIGN);
void reportFoc();

// end stop spring (volts per radian past the end, per unit of "e") + damping (volts per rad/s)
const float ENDSTOP_K = 20;
const float ENDSTOP_C = 0.08;
String line;

// Power follows the Pi: the knob has its own battery, so when the truck (and the Pi) turns off
// it would just keep running. No USB host for HOST_GONE_MS -> power down. On battery, dropping
// the power-hold latch cuts power outright; plugging back into a powered USB port boots it.
// If we're still alive after that, USB power is there without a host (a hub that stays on):
// deep sleep and peek for the host every SLEEP_CHECK_S.
const uint32_t HOST_GONE_MS = 15000;
const uint64_t SLEEP_CHECK_S = 10;
uint32_t host_seen_at = 0;

template <typename T> T clampv(T v, T lo, T hi) { return v < lo ? lo : (v > hi ? hi : v); }

void updateDerivative() {
  // same tuning curve as scottbez1 / stock: less D for wide detents
  const float lo = cfg.strength * 0.08f, hi = cfg.strength * 0.02f;
  const float raw = lo + (hi - lo) / (radians(8) - radians(3)) * (cfg.width - radians(3));
  motor.PID_velocity.D = clampv(raw, fminf(lo, hi), fmaxf(lo, hi));
}

void buzz(float strength) {
  for (int dir : {1, -1}) {
    motor.move(dir * strength);
    for (int i = 0; i < 3; i++) { motor.loopFOC(); delay(2); }
  }
  motor.move(0);
  motor.loopFOC();
}

void handleCommand(const String &cmd) {
  if (display_command(cmd)) return;
  char c = cmd.length() ? cmd[0] : 0;
  float v = cmd.length() > 2 ? cmd.substring(2).toFloat() : 0;
  switch (c) {
    case 'w': cfg.width = radians(clampv(v, 1.0f, 180.0f)); break;
    case 's': cfg.strength = clampv(v, 0.0f, 2.0f); break;
    case 'e': cfg.endstop = clampv(v, 0.0f, 2.0f); break;
    case 'n': cfg.num_positions = max(0, (int)v); break;
    case 'p': cfg.position = (int)v; break;
    case 'b': buzz(3); break;
    case '?': reportFoc(); return;
    case 'a':
      align(cmd.length() > 2 ? clampv(v, 0.0f, 5.0f) : DEF_VOLTAGE_SENSOR_ALIGN);
      updateDerivative();
      last_reported = INT32_MIN;
      Serial.println("ok ready");   // same as a boot: the host restores the screen + detents
      return;
    default: Serial.printf("err unknown '%s'\n", cmd.c_str()); return;
  }
  if (cfg.num_positions > 0) cfg.position = clampv(cfg.position, 0, cfg.num_positions - 1);
  detent_center = FRAME * motor.shaft_angle;
  updateDerivative();
  last_reported = INT32_MIN;  // re-announce position
  Serial.printf("ok w=%.1f s=%.2f e=%.2f n=%d p=%d\n", degrees(cfg.width), cfg.strength, cfg.endstop, cfg.num_positions, cfg.position);
}

void sleepUntilHost() {
  // hold the power latch low and the backlight off through deep sleep (pins float otherwise)
  for (gpio_num_t pin : {(gpio_num_t)PIN_POWER_HOLD, (gpio_num_t)13 /* TFT_BL */}) {
    gpio_set_direction(pin, GPIO_MODE_OUTPUT);
    gpio_set_level(pin, 0);
    gpio_hold_en(pin);
  }
  gpio_deep_sleep_hold_en();
  esp_sleep_enable_timer_wakeup(SLEEP_CHECK_S * 1000000ULL);
  esp_deep_sleep_start();
}

void powerDown() {
  Serial.println("off: no host");
  motor.move(0);
  motor.loopFOC();
  motor.disable();
  display_off();
  delay(50);
  digitalWrite(PIN_POWER_HOLD, LOW);  // on battery: power is gone here
  delay(1000);
  sleepUntilHost();                   // still running = on USB power with no host
}

// spin the FOC loop at a fixed voltage for `ms` (the self-check push)
static void push(float volts, uint32_t ms) {
  uint32_t t0 = millis();
  while (millis() - t0 < ms) { motor.move(volts); motor.loopFOC(); }
}

void reportFoc() {
  Serial.printf("foc %s tries=%u why=%s moved=%.1f en=%d dir=%d zea=%.3f\n", foc.ok ? "ok" : "fail",
                (unsigned)foc.tries, foc.why, foc.moved_deg, (int)motor.enabled,
                motor.sensor_direction == Direction::CCW ? -1 : 1, motor.zero_electric_angle);
}

// One alignment attempt. `align_volts` < the default only for testing a failure.
bool align(float align_volts) {
  foc.tries++;
  Direction known = motor.sensor_direction;
  motor.sensor_direction = Direction::UNKNOWN;   // redo both: direction + electrical zero
  motor.zero_electric_angle = NOT_SET;
  motor.voltage_sensor_align = align_volts;
  motor.enable();
  int found = motor.initFOC();   // twitches for a sec, don't touch it
  motor.voltage_sensor_align = DEF_VOLTAGE_SENSOR_ALIGN;
  foc.moved_deg = 0;
  if (!found) {
    foc.ok = false;
    foc.why = "no-movement";     // initFOC already disabled the motor
    // it bailed before finding a direction, and shaft angle = direction * encoder: put back the
    // last one found, or position would freeze too (first boot: none yet, frozen until a retry works)
    if (motor.sensor_direction == Direction::UNKNOWN) motor.sensor_direction = known;
  } else {
    // self-check: push +CHECK_VOLTS, it must turn the shaft forward; then back to where it was
    motor.loopFOC();
    float a0 = motor.shaft_angle;
    push(CHECK_VOLTS, 40);
    float a1 = motor.shaft_angle;
    push(-CHECK_VOLTS, 40);
    push(0, 5);
    foc.moved_deg = degrees(a1 - a0);
    foc.ok = foc.moved_deg >= CHECK_MIN_DEG;
    foc.why = foc.ok ? "-" : (foc.moved_deg <= -CHECK_MIN_DEG ? "backwards" : "weak");
    if (!foc.ok) motor.disable();   // a bad zero angle pushes the wrong way: no torque beats that
  }
  FRAME = DIR * (motor.sensor_direction == Direction::CCW ? -1 : 1);
  detent_center = FRAME * motor.shaft_angle;
  foc.failed_tries = foc.ok ? 0 : foc.failed_tries + 1;
  // back off while it keeps failing (each try blocks ~4s and twitches the knob): 3s, 10s, 30s, and
  // after 10 in a row (a broken motor, not a hand) every 5 min
  foc.retry_at = millis() + (foc.failed_tries <= 2 ? 3000 : foc.failed_tries <= 4 ? 10000
                             : foc.failed_tries <= 10 ? 30000 : 300000);
  reportFoc();
  return foc.ok;
}

void setup() {
  if (esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_TIMER) {
    // woke from the no-host sleep: only boot for real (motor alignment twitch, screen) if a
    // host is there now. SOF frames show up within ~a second of the host enumerating us.
    Serial.begin(115200);
    delay(2000);
    if (!HWCDC::isPlugged()) sleepUntilHost();
  }
  gpio_hold_dis((gpio_num_t)PIN_POWER_HOLD);
  gpio_hold_dis((gpio_num_t)13);
  gpio_deep_sleep_hold_dis();
  pinMode(PIN_POWER_HOLD, OUTPUT);
  digitalWrite(PIN_POWER_HOLD, HIGH);  // keep the power latch on when running from battery
  pinMode(PIN_PUSH, INPUT_PULLUP);

  // default USB RX buffer is 256 bytes; a 40-item menu line overflowed it and dropped newlines
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);
  delay(500);
  Serial.println("ranger-knob hello");
  display_begin();

  sensor.init();
  motor.linkSensor(&sensor);
  driver.pwm_frequency = 50000;
  driver.voltage_power_supply = 5;
  driver.init();
  motor.linkDriver(&driver);
  motor.foc_modulation = FOCModulationType::SpaceVectorPWM;
  motor.controller = MotionControlType::torque;
  motor.PID_velocity.I = 0;
  motor.PID_velocity.output_ramp = 10000;
  motor.PID_velocity.limit = 10;
  motor.voltage_limit = 5;
  motor.LPF_velocity.Tf = 0.01;
  motor.velocity_limit = 40;
  SimpleFOCDebug::enable(&Serial);   // "MOT: ..." lines: what the alignment saw
  motor.init();
  align();   // aligns on boot — knob twitches for a sec, don't touch it (loop() retries a failure)
  updateDerivative();
  Serial.printf("sensor_direction %d\n", motor.sensor_direction == Direction::CCW ? -1 : 1);
  Serial.println("ok ready");
  host_seen_at = millis();
}

void loop() {
  if (HWCDC::isPlugged()) {
    host_seen_at = millis();
  } else if (millis() - host_seen_at > HOST_GONE_MS) {
    powerDown();
  }

  // a failed alignment = no clicks: keep retrying (hands off by then, or the bump is over).
  // A try blocks the loop ~4s; serial lines wait in the 4096-byte RX buffer, and the host
  // resends the screen on every "foc" line anyway.
  if (!foc.ok && (int32_t)(millis() - foc.retry_at) >= 0 && align()) {
    updateDerivative();
    last_reported = INT32_MIN;
    Serial.println("ok ready");
  }

  // serial commands
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (line.length()) handleCommand(line);
      line = "";
    } else if (line.length() < 1024) {  // screen commands carry a whole menu
      line += ch;
    }
  }

  // detent haptics (port of the scottbez1 / stock loop, minus idle drift correction)
  motor.loopFOC();
  float to_center = FRAME * motor.shaft_angle - detent_center;
  if (to_center > cfg.width * cfg.snap && (cfg.num_positions <= 0 || cfg.position > 0)) {
    detent_center += cfg.width;
    to_center -= cfg.width;
    cfg.position--;
  } else if (to_center < -cfg.width * cfg.snap && (cfg.num_positions <= 0 || cfg.position < cfg.num_positions - 1)) {
    detent_center -= cfg.width;
    to_center += cfg.width;
    cfg.position++;
  }
  float dead = clampv(to_center, fmaxf(-cfg.width * 0.2f, -radians(1)), fminf(cfg.width * 0.2f, radians(1)));
  bool out_of_bounds = cfg.num_positions > 0 &&
      ((to_center > 0 && cfg.position == 0) || (to_center < 0 && cfg.position == cfg.num_positions - 1));
  motor.PID_velocity.P = cfg.strength * 4;

  // the spring alone feels soft on this motor, so knock once when you push into an end
  if (out_of_bounds && fabsf(to_center) > cfg.width * 0.35f && !edge_bumped) {
    edge_bumped = true;
    buzz(4);
  } else if (!out_of_bounds || fabsf(to_center) < cfg.width * 0.15f) {
    edge_bumped = false;
  }
  float torque;
  if (out_of_bounds) {
    // end stop: stiff spring that saturates at full voltage (so it never gives up, however far
    // you force it) + damping so the stiff spring can't bounce itself into a spin
    float velocity = FRAME * motor.shaft_velocity;
    torque = clampv(-ENDSTOP_K * cfg.endstop * to_center - ENDSTOP_C * velocity,
                    -motor.voltage_limit, motor.voltage_limit);
  } else {
    torque = motor.PID_velocity(-to_center + dead);
  }
  motor.move(fabsf(motor.shaft_velocity) > 60 ? 0 : FRAME * torque);

  // report on change, and re-announce every second anyway: the host drops position reports
  // while it's mid-config (so a stale one can't leak into a new screen), and a turn that
  // landed in that window used to leave the dashboard a click behind until the next turn
  static uint32_t last_heartbeat = 0;
  if (cfg.position != last_reported || millis() - last_heartbeat > 1000) {
    Serial.printf("pos %d\n", cfg.position);
    last_reported = cfg.position;
    last_heartbeat = millis();
    display_position(cfg.position);
  }

  // "button": tap the middle of the screen (how the stock firmware clicked), or the side button.
  // 15ms debounce
  bool down = display_touch_down() || digitalRead(PIN_PUSH) == LOW;
  if (down != pressed && millis() - press_changed_at > 15) {
    pressed = down;
    press_changed_at = millis();
    Serial.println(pressed ? "press" : "release");
    if (pressed) {
      long_sent = false;
      buzz(5);
    } else if (!long_sent) {
      Serial.println("click");
    }
  }
  if (pressed && !long_sent && millis() - press_changed_at > LONG_PRESS_MS) {
    long_sent = true;
    Serial.println("long");
    buzz(5);
  }
}
