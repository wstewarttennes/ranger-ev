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
//                 "m" / "v" / "i" / "x"  screen content, see display.cpp (not acked)
#include <Arduino.h>
#include <SPI.h>
#include <SimpleFOC.h>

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

// end stop spring (volts per radian past the end, per unit of "e") + damping (volts per rad/s)
const float ENDSTOP_K = 20;
const float ENDSTOP_C = 0.08;
String line;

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
    default: Serial.printf("err unknown '%s'\n", cmd.c_str()); return;
  }
  if (cfg.num_positions > 0) cfg.position = clampv(cfg.position, 0, cfg.num_positions - 1);
  detent_center = FRAME * motor.shaft_angle;
  updateDerivative();
  last_reported = INT32_MIN;  // re-announce position
  Serial.printf("ok w=%.1f s=%.2f e=%.2f n=%d p=%d\n", degrees(cfg.width), cfg.strength, cfg.endstop, cfg.num_positions, cfg.position);
}

void setup() {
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
  motor.init();
  motor.initFOC();  // aligns on boot — knob twitches for a sec, don't touch it
  FRAME = DIR * (motor.sensor_direction == Direction::CCW ? -1 : 1);
  detent_center = FRAME * motor.shaft_angle;
  updateDerivative();
  Serial.printf("sensor_direction %d\n", motor.sensor_direction == Direction::CCW ? -1 : 1);
  Serial.println("ok ready");
}

void loop() {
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
