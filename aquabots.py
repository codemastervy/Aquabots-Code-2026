"""Shared by controller2bot.py and controller2botog.py: the pad, the serial link and the motor mapping.

Serial protocol (must match aquabot_receiver.ino): "<motor_index>,<speed>\\n", speed 0-255.
Index 0 is all-stop. A speed of 0 stops only that direction.
"""

import argparse
import sys
import time

BAUD = 9600
DEADZONE = 0.15
LOOP_SECONDS = 0.05
KEEPALIVE_SECONDS = 0.25   # the Mega stops everything after 0.75 s without a command
RECONNECT_SECONDS = 2.0

SPEED_FULL = 255
SPEED_SLOW = 100

ALL_STOP = 0
# Motor index map: MUST match aquabot_receiver.ino's indexMap. name: (forward, reverse)
MOTORS = {"left": (8, 7), "right": (4, 3), "lift1": (2, 5), "lift2": (6, 9)}

# PS4 pad, as pygame 2 numbers it
AXIS_LX, AXIS_LY, AXIS_RX, AXIS_RY, AXIS_LT, AXIS_RT = range(6)
CROSS, TRIANGLE = 0, 3

# USB makers of Arduino boards and of the serial chips on the copies
ARDUINO_VENDORS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}


def apply_deadzone(value, deadzone=DEADZONE):
    """0 inside the dead zone, then smoothly up to 1 from its edge."""
    if abs(value) < deadzone:
        return 0.0
    return (abs(value) - deadzone) / (1 - deadzone) * (1 if value > 0 else -1)


def drive(forward, turn, lift):
    """Motor powers in [-1, 1]. Positive turn is to the right: the left motor pushes harder."""
    left, right = forward + turn, forward - turn
    scale = max(1.0, abs(left), abs(right))   # keeps the turn when both ask for more than full power
    lift = max(-1.0, min(1.0, lift))
    return {"left": left / scale, "right": right / scale, "lift1": lift, "lift2": lift}


class Triggers:
    """Triggers rest at -1, but the pad reports 0 (half pressed) until each has been touched once."""

    def __init__(self):
        self.seen = set()

    def read(self, pad, axis):
        value = pad.get_axis(axis)
        if axis not in self.seen:
            if value == 0:
                return 0.0
            self.seen.add(axis)
        pressed = (value + 1) / 2
        return 0.0 if pressed < 0.05 else min(1.0, pressed)


def current_scheme(pad, triggers):
    """Left stick = up/down, triggers = forward/back, right stick = turn."""
    forward = triggers.read(pad, AXIS_RT) - triggers.read(pad, AXIS_LT)
    return drive(forward, apply_deadzone(pad.get_axis(AXIS_RX)), -apply_deadzone(pad.get_axis(AXIS_LY)))


def original_scheme(pad, triggers):
    """Triggers = up/down, right stick = forward/back, left stick = turn."""
    lift = triggers.read(pad, AXIS_RT) - triggers.read(pad, AXIS_LT)
    return drive(-apply_deadzone(pad.get_axis(AXIS_RY)), apply_deadzone(pad.get_axis(AXIS_LX)), lift)


class MotorLink:
    """Sends motor powers over serial: only what changed, plus a repeat so the Mega's watchdog stays happy.

    Sending all eight values 20 times a second is more than 9600 baud can carry, and the queue made the ROV lag.
    `open_port` returns an open serial port or None. If the cable drops it is called again every few seconds.
    """

    def __init__(self, open_port, clock=time.monotonic):
        self.open_port = open_port
        self.clock = clock
        self.speed_cap = SPEED_FULL
        self.sent = {}
        self.last_send = self.last_try = None
        self.ser = open_port()

    def _write(self, index, speed):
        self.ser.write(f"{index},{speed}\n".encode())

    def send(self, powers):
        if self.ser is None and not self._reopen():
            return
        now = self.clock()
        repeat = self.last_send is None or now - self.last_send >= KEEPALIVE_SECONDS
        try:
            for name, power in powers.items():
                speed = int(max(-1.0, min(1.0, power)) * self.speed_cap)
                if repeat or self.sent.get(name) != speed:
                    self._set(name, speed)
        except OSError as e:   # pyserial's errors are OSErrors
            print(f"Arduino lost ({e}). Trying again...")
            self._drop()
            return
        if repeat:
            self.last_send = now

    def _set(self, name, speed):
        forward, reverse = MOTORS[name]
        if speed == 0:   # a 0 stops one direction only, so both need one
            self._write(forward, 0)
            self._write(reverse, 0)
        else:            # the Mega zeroes the other direction by itself
            self._write(forward if speed > 0 else reverse, abs(speed))
        self.sent[name] = speed

    def _reopen(self):
        if self.last_try is not None and self.clock() - self.last_try < RECONNECT_SECONDS:
            return False
        self.ser = self.open_port()
        self.last_try = self.clock()
        return self.ser is not None

    def _drop(self):
        self.sent, self.last_send, self.last_try = {}, None, self.clock()
        try:
            self.ser.close()
        except Exception:
            pass
        self.ser = None

    def stop(self):
        """All motors off now. Never raises: the Mega's watchdog covers a dead cable."""
        self.sent, self.last_send = {}, None
        if self.ser is None:
            return
        try:
            self._write(ALL_STOP, 0)
            self.ser.flush()
        except Exception as e:
            print(f"Could not send the stop ({e}). The Mega stops by itself within a second.")
            self._drop()

    def close(self):
        self.stop()
        if self.ser:
            self._drop()


def arduino_ports(ports):
    """Boards that look like an Arduino. Other ports are left alone: they may be a printer or a modem."""
    return [p for p in ports if p.vid in ARDUINO_VENDORS or "arduino" in f"{p.manufacturer} {p.description}".lower()]


def open_serial(port=None, baud=BAUD):
    """The open serial port, or None. Without a port name, tries every board that looks like an Arduino."""
    import serial
    import serial.tools.list_ports

    found = list(serial.tools.list_ports.comports())
    names = [port] if port else [p.device for p in arduino_ports(found)]
    for name in names:
        try:
            ser = serial.Serial(name, baud, timeout=1, write_timeout=1)
        except (serial.SerialException, OSError, ValueError) as e:
            print(f"Could not open {name}: {e}")
            continue
        time.sleep(2)  # the Mega restarts when the port opens
        print(f"Connected to {name}")
        return ser
    if not port:
        print("No Arduino found. Plug it in, or name its port with --port.")
        for p in found:
            print(f"  {p.device}  {p.description}")
    return None


class PrintedSerial:
    """Stands in for the Arduino with --dry-run."""

    def write(self, data):
        index, speed = data.decode().strip().split(",")
        names = {i: f"{m} {d}" for m, pair in MOTORS.items() for i, d in zip(pair, ("forward", "reverse"))}
        print(names.get(int(index), "all stop"), speed)

    def flush(self):
        pass

    def close(self):
        pass


def connect_pad(pygame, number=0):
    if pygame.joystick.get_count() <= number:
        return None
    pad = pygame.joystick.Joystick(number)
    pad.init()
    if pad.get_numaxes() < 6:
        print(f"{pad.get_name()} has no two sticks and two triggers, so it can't steer the ROV")
        return None
    print(f"Controller: {pad.get_name()}")
    return pad


def run(pygame, link, scheme, pad, sleep=time.sleep):
    """Steers until the window or Ctrl+C ends it."""
    triggers = Triggers()
    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return
            if event.type == pygame.JOYDEVICEREMOVED and pad and event.instance_id == pad.get_instance_id():
                # Without this the last stick position would be sent for ever.
                pad = None
                link.stop()
                print("Controller lost: motors stopped. Connect it again to go on.")
            elif event.type == pygame.JOYDEVICEADDED and pad is None:
                pad = connect_pad(pygame)
                triggers = Triggers()
            elif event.type == pygame.JOYBUTTONDOWN and event.button == TRIANGLE:
                link.speed_cap = SPEED_FULL
                print("Speed: FULL")
            elif event.type == pygame.JOYBUTTONDOWN and event.button == CROSS:
                link.speed_cap = SPEED_SLOW
                print("Speed: SLOW")
        if pad:
            link.send(scheme(pad, triggers))
        sleep(LOOP_SECONDS)


def main(scheme, description, argv=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--port", help="serial port of the Arduino, such as COM5 or /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=BAUD, help="must match the sketch (default %(default)s)")
    parser.add_argument("--slow", action="store_true", help="start at the slow speed")
    parser.add_argument("--dry-run", action="store_true", help="print the commands instead of sending them")
    args = parser.parse_args(argv)

    try:
        import pygame
    except ImportError:
        sys.exit("pygame is missing. Run: pip install -r requirements.txt")

    pygame.init()
    link = None
    try:
        pad = connect_pad(pygame)
        if pad is None:
            sys.exit("No usable controller is connected.")
        link = MotorLink(PrintedSerial if args.dry_run else lambda: open_serial(args.port, args.baud))
        if link.ser is None:
            sys.exit(1)
        if args.slow:
            link.speed_cap = SPEED_SLOW
        print("Ready. Ctrl+C stops everything.")
        run(pygame, link, scheme, pad)
    except KeyboardInterrupt:
        print("\nStopped")
    finally:
        if link:
            link.close()
        pygame.quit()
