#include "Arduino.h"
#include "../aquabot_receiver.ino"

int failures = 0;
#define CHECK(x) if (!(x)) { failures++; printf("line %d: %s\n", __LINE__, #x); }

void send(const std::string &s) { Serial.in += s; while (Serial.available()) loop(); }
void fresh() { now_ms += 10; stopAllMotors(); setAllEnabled(false); send("\n"); }

int main() {
  setup();
  CHECK(pins[22] == 0 && pins[29] == 0);

  // What the old scripts sent: forward, then "reverse 0".
  send("8,200\n7,0\n");
  CHECK(pwm[2] == 200 && pwm[3] == 0 && pins[22] == 1 && pins[29] == 1);
  send("7,90\n");
  CHECK(pwm[2] == 0 && pwm[3] == 90);
  send("7,0\n");
  CHECK(pwm[3] == 0);

  // Every index reaches its own pin.
  const int map[8][2] = {{8, 2}, {7, 3}, {4, 4}, {3, 5}, {2, 6}, {5, 7}, {6, 8}, {9, 9}};
  for (auto &m : map) {
    send("0,0\n" + std::to_string(m[0]) + ",55\n");
    for (int p = 2; p < 10; p++) CHECK(pwm[p] == (p == m[1] ? 55 : 0));
  }
  send("0,9\n");
  for (int p = 2; p < 10; p++) CHECK(pwm[p] == 0);

  // Garbage does nothing, not even wake the modules or feed the watchdog.
  fresh();
  for (const char *bad : {"x,5\n", "8\n", ",5\n", "8,\n", "8,-5\n", "8,256\n", "8,20x\n", "88,5\n", "8,000000000200\n", "8,1,2\n"}) {
    send(bad);
    CHECK(pwm[2] == 0 && pins[22] == 0);
  }
  send("8,1"); send("23\r\n");   // a line in two pieces, Windows line end
  CHECK(pwm[2] == 123);

  now_ms += 740; loop();
  CHECK(pwm[2] == 123);
  send("rubbish\n");
  now_ms += 20; loop();
  CHECK(pwm[2] == 0 && pins[22] == 0 && pins[23] == 0);
  send("4,10\n");
  CHECK(pwm[4] == 10 && pwm[2] == 0 && pins[24] == 1);

  CHECK(!both_on);
  puts(failures ? "FAILED" : "sketch ok");
  return failures;
}
