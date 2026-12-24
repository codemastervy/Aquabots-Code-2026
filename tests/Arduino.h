// Just enough Arduino to run the sketch on a computer.
#pragma once
#include <cstdint>
#include <cstdio>
#include <string>
#define HIGH 1
#define LOW 0
#define OUTPUT 1
inline int pwm[64], pins[64];
inline unsigned long now_ms = 0;
inline bool both_on = false;
inline unsigned long millis() { return now_ms; }
inline void pinMode(int, int) {}
inline void digitalWrite(int p, int v) { pins[p] = v; }
inline void analogWrite(int p, int v) {
  pwm[p] = v;
  for (int i = 2; i < 10; i += 2) both_on |= pwm[i] && pwm[i + 1];
}
struct FakeSerial {
  std::string in;
  void begin(long) {}
  int available() { return (int)in.size(); }
  int read() { char c = in[0]; in.erase(0, 1); return c; }
};
inline FakeSerial Serial;
