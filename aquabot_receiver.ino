/*
  AquaBots ROV - Arduino Mega receiver
  Pairs with controller2bot.py or controller2botog.py (PS4 controller -> serial -> Mega)

  Serial protocol from Python: "<motorIndex>,<speed>\n"
    motorIndex: 2-9 (see indexMap below), or 0 = stop everything
    speed:      0-255 (already scaled in Python). 0 stops only that direction.

  Wiring (BTS7960 logic pins):
    Motor 0 - Left Drive : RPWM=2  LPWM=3  R_EN=22 L_EN=23
    Motor 1 - Right Drive: RPWM=4  LPWM=5  R_EN=24 L_EN=25
    Motor 2 - Lift 1     : RPWM=6  LPWM=7  R_EN=26 L_EN=27
    Motor 3 - Lift 2     : RPWM=8  LPWM=9  R_EN=28 L_EN=29
*/

const uint8_t NUM_MODULES = 4;

// index 0=Left, 1=Right, 2=Lift1, 3=Lift2
const uint8_t RPWM_PIN[NUM_MODULES] = {2, 4, 6, 8};
const uint8_t LPWM_PIN[NUM_MODULES] = {3, 5, 7, 9};
const uint8_t R_EN_PIN[NUM_MODULES] = {22, 24, 26, 28};
const uint8_t L_EN_PIN[NUM_MODULES] = {23, 25, 27, 29};

// Track commanded PWM per module per direction, so a stop can zero
// only the value that changed without touching the other direction.
uint8_t rpwmValue[NUM_MODULES] = {0, 0, 0, 0};
uint8_t lpwmValue[NUM_MODULES] = {0, 0, 0, 0};

// Maps each Python motor index (2-9) to a module + direction.
// direction: true = forward (RPWM), false = reverse (LPWM)
struct IndexMap {
  int8_t module;   // -1 = ignored (not a real motor, e.g. indices 0/1)
  bool forward;
};

IndexMap indexMap[10]; // sized for indices 0-9

bool modulesEnabled = false;

// The line being received. Longest valid one: "9,255".
char lineBuffer[8];
uint8_t lineLength = 0;
bool lineTooLong = false;

unsigned long lastCommandMs = 0;
const unsigned long WATCHDOG_TIMEOUT_MS = 750; // disable all motors if no data this long

void buildIndexMap() {
  for (int i = 0; i < 10; i++) indexMap[i] = {-1, true};
  indexMap[8] = {0, true};   // Left forward
  indexMap[7] = {0, false};  // Left reverse
  indexMap[4] = {1, true};   // Right forward
  indexMap[3] = {1, false};  // Right reverse
  indexMap[2] = {2, true};   // Lift1 forward
  indexMap[5] = {2, false};  // Lift1 reverse
  indexMap[6] = {3, true};   // Lift2 forward
  indexMap[9] = {3, false};  // Lift2 reverse
  // indices 0 and 1: no mapping (module = -1), used as all-stop below
}

void setAllEnabled(bool enabled) {
  modulesEnabled = enabled;
  for (uint8_t i = 0; i < NUM_MODULES; i++) {
    digitalWrite(R_EN_PIN[i], enabled ? HIGH : LOW);
    digitalWrite(L_EN_PIN[i], enabled ? HIGH : LOW);
  }
}

void stopAllMotors() {
  for (uint8_t i = 0; i < NUM_MODULES; i++) {
    rpwmValue[i] = 0;
    lpwmValue[i] = 0;
    analogWrite(RPWM_PIN[i], 0);
    analogWrite(LPWM_PIN[i], 0);
  }
}

void applyMotor(uint8_t module, bool forward, uint8_t speed) {
  // A 0 stops this direction only. It must not cancel the other one: "forward 200" is
  // often followed by "reverse 0".
  if (speed > 0) {
    // Never drive both directions at once: the other one goes off first.
    if (forward) {
      lpwmValue[module] = 0;
      analogWrite(LPWM_PIN[module], 0);
    } else {
      rpwmValue[module] = 0;
      analogWrite(RPWM_PIN[module], 0);
    }
  }
  if (forward) {
    rpwmValue[module] = speed;
    analogWrite(RPWM_PIN[module], speed);
  } else {
    lpwmValue[module] = speed;
    analogWrite(LPWM_PIN[module], speed);
  }
}

// Reads up to maxDigits digits. Returns -1 if there is anything else.
int readNumber(const char *text, uint8_t length, uint8_t maxDigits) {
  if (length == 0 || length > maxDigits) return -1;
  int value = 0;
  for (uint8_t i = 0; i < length; i++) {
    if (text[i] < '0' || text[i] > '9') return -1;
    value = value * 10 + (text[i] - '0');
  }
  return value;
}

// One whole line without its line end. Anything that isn't exactly "index,speed" is ignored,
// and doesn't count as a sign of life for the watchdog.
void handleLine(const char *line, uint8_t length) {
  uint8_t comma = 0;
  while (comma < length && line[comma] != ',') comma++;
  if (comma == length) return;

  int idx = readNumber(line, comma, 1);
  int speed = readNumber(line + comma + 1, length - comma - 1, 3);
  if (idx < 0 || speed < 0 || speed > 255) return;

  lastCommandMs = millis();
  if (indexMap[idx].module == -1) {
    stopAllMotors(); // indices 0 and 1: all-stop
    return;
  }
  applyMotor(indexMap[idx].module, indexMap[idx].forward, (uint8_t)speed);
  if (!modulesEnabled) setAllEnabled(true); // first valid command
}

void setup() {
  Serial.begin(9600);

  for (uint8_t i = 0; i < NUM_MODULES; i++) {
    pinMode(RPWM_PIN[i], OUTPUT);
    pinMode(LPWM_PIN[i], OUTPUT);
    pinMode(R_EN_PIN[i], OUTPUT);
    pinMode(L_EN_PIN[i], OUTPUT);
  }

  buildIndexMap();
  stopAllMotors();
  setAllEnabled(false); // stay disabled until first good command arrives

  lastCommandMs = millis();
}

void loop() {
  // --- Take in what has arrived, without waiting for the rest of a line ---
  // At most 64 characters a time, so a flood of data can't keep the watchdog from running.
  for (uint8_t n = 0; n < 64 && Serial.available() > 0; n++) {
    char c = Serial.read();
    if (c == '\n') {
      if (!lineTooLong) handleLine(lineBuffer, lineLength);
      lineLength = 0;
      lineTooLong = false;
    } else if (c != '\r') {
      if (lineLength < sizeof(lineBuffer)) lineBuffer[lineLength++] = c;
      else lineTooLong = true;
    }
  }

  // --- Watchdog: no valid command recently -> cut all motors ---
  if (millis() - lastCommandMs > WATCHDOG_TIMEOUT_MS) {
    stopAllMotors();
    setAllEnabled(false);
  }
}
