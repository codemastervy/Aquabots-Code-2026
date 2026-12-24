# AquaBots ROV Controller

A PS4-controller-driven control system for a 4-thruster underwater ROV: a PC reads the
gamepad and streams motor commands over serial to an Arduino Mega, which drives four
BTS7960 motor driver modules.

```
PS4 controller --(USB)--> PC (Python / pygame) --(serial)--> Arduino Mega --(PWM)--> 4x BTS7960 --> thrusters
```

## Files

| File | Runs on | Purpose |
|---|---|---|
| `controller2bot.py` | PC | Reads the PS4 pad and sends motor commands. **Current** control scheme: left stick = up/down, triggers + right stick = forward/back/turn. |
| `controller2botog.py` | PC | Same job, **original** control scheme: triggers = up/down, right stick = forward/back, left stick = turn. |
| `aquabots.py` | PC | What both scripts share: reading the pad, mixing, and the serial link. |
| `aquabot_receiver.ino` | Arduino Mega | Parses incoming serial commands and drives the four BTS7960 modules accordingly. |

Only run one of the two Python scripts at a time. They differ only in the
stick/trigger layout. Pick whichever control feel
you prefer.

## Hardware

- Arduino Mega 2560
- 4x BTS7960 motor driver modules
- 4x thrusters: Left Drive, Right Drive, Lift 1, Lift 2
- PS4 controller (connected to the PC via USB or Bluetooth)
- Separate motor power supply/battery for the BTS7960 `B+`/`B-` inputs

### Wiring

| BTS7960 module | Motor | RPWM | LPWM | R_EN | L_EN |
|---|---|---|---|---|---|
| 0 | Left Drive | 2 | 3 | 22 | 23 |
| 1 | Right Drive | 4 | 5 | 24 | 25 |
| 2 | Lift 1 | 6 | 7 | 26 | 27 |
| 3 | Lift 2 | 8 | 9 | 28 | 29 |

Notes:
- BTS7960 `VCC`/`GND` (logic side) connect to the Mega's `5V`/`GND`.
- BTS7960 `B+`/`B-` (motor power) connect to the battery, **not** the Mega — grounds
  must still be common between the Mega, all four modules, and the battery.
- `R_IS`/`L_IS` (current sense) are unused and can be left disconnected.
- Never let RPWM and LPWM drive the same module at the same time — both the Python
  scripts and the Arduino sketch are written to prevent this, so don't bypass either
  side's logic when modifying the code.

## Serial protocol

The Python scripts and the Arduino sketch agree on a single text protocol:

```
<motor_index>,<speed>\n
```

- `speed` is an integer 0–255. A 0 stops only that direction; anything above 0 switches the
  other direction off first.
- Lines that are not exactly this are ignored, and do not keep the watchdog happy.
- `motor_index` is one of:

| Index | Meaning |
|---|---|
| 0 (or 1) | All-stop (speed value is ignored) |
| 2 | Lift 1 forward |
| 3 | Right Drive reverse |
| 4 | Right Drive forward |
| 5 | Lift 1 reverse |
| 6 | Lift 2 forward |
| 7 | Left Drive reverse |
| 8 | Left Drive forward |
| 9 | Lift 2 reverse |

If this mapping ever changes, it must be updated in **both** the Python
`MOTORS` table (`aquabots.py`) and the Arduino `indexMap` in the same commit — they're
two independent files describing one shared protocol.

## Setup

### Arduino side
1. Open `aquabot_receiver.ino` in the Arduino IDE.
2. Select **Board: Arduino Mega 2560** and the correct port.
3. Upload.

### PC side
1. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
2. Plug in the PS4 controller and connect the Arduino Mega via USB.
3. Run one of:
   ```
   python controller2bot.py
   python controller2botog.py
   ```
   The script looks for a board that is (or looks like) an Arduino and leaves other serial
   ports alone.

| Option | Does |
|---|---|
| `--port COM5` | Use this serial port |
| `--slow` | Start at the slow speed |
| `--dry-run` | Print the motor commands; no Arduino needed. Good for checking the controls |
| `--baud 9600` | Must match `Serial.begin` in the sketch |

## Controls

Both scripts share these button controls:

| Button | Action |
|---|---|
| TRIANGLE | Full speed (255) |
| CROSS | Slow / precision speed (100) |

**`controller2bot.py`** (current scheme):
- Left stick vertical — up / down
- Right trigger — forward, left trigger — back
- Right stick horizontal — turning

**`controller2botog.py`** (original scheme):
- Right trigger — up, left trigger — down
- Right stick vertical — forward / back
- Left stick horizontal — turning

## Safety behavior

- **Startup**: the Mega keeps all four BTS7960 modules disabled (`R_EN`/`L_EN` LOW)
  until it receives its first valid serial command, avoiding a floating-PWM twitch
  at power-on.
- **Watchdog**: if the Mega goes 750ms without a valid command (dropped USB,
  crashed Python script), it force-stops and disables all
  four modules. Adjust `WATCHDOG_TIMEOUT_MS` in the sketch if needed.
- **Controller lost**: the PC stops the motors at once and goes on when the pad is back.
- **Cable lost**: the Mega stops by its watchdog; the PC keeps trying to connect again.
- **Triggers**: a pad reports untouched triggers as half pressed, so a trigger does nothing
  until you have touched it once.
- **Clean shutdown**: both Python scripts send the all-stop in a `finally:` block, so
  closing the script normally, hitting Ctrl+C, or an unexpected exception should
  all leave the thrusters off.

## Known limitations / TODO

- Bench-test the full chain (PC → Mega → BTS7960 → motor) out of the water before
  each new session, especially after any change to the index mapping.

## Tests

```
pip install pytest
python -m pytest
```

They run the Python side against a pretend serial port, and the real sketch compiled with `g++`.
