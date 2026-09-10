"""
AquaBots ROV controller - PS4 pad -> serial -> Arduino Mega

Control scheme (original / "og"):
  Triggers            -> up / down (lift motors)
  Right stick vertical -> forward / back
  Left stick horizontal -> turning

Serial protocol (must match aquabot_receiver.ino):
  "<motor_index>,<speed>\n"
    motor_index : 2-9  (see MOTOR_* constants below)
    speed       : 0-255

  motor_index 0 or 1 is treated by the Arduino as an explicit
  ALL-STOP signal, regardless of the speed value sent with it.
"""

import sys
import time

import pygame
import serial
import serial.tools.list_ports

BAUD = 9600
DEADZONE = 0.15

# Speed presets, selected with TRIANGLE / CROSS
SPEED_FULL = 255
SPEED_SLOW = 100

# --- Motor index map: MUST match aquabot_receiver.ino's indexMap ---
ALL_STOP = 0          # sent with any speed value; Arduino stops everything

LEFT_FWD = 8
LEFT_REV = 7
RIGHT_FWD = 4
RIGHT_REV = 3
LIFT1_FWD = 2
LIFT1_REV = 5
LIFT2_FWD = 6
LIFT2_REV = 9

ALL_MOTOR_INDICES = (
    LEFT_FWD, LEFT_REV, RIGHT_FWD, RIGHT_REV,
    LIFT1_FWD, LIFT1_REV, LIFT2_FWD, LIFT2_REV,
)


def find_serial_port(baud):
    """Try every available COM port and return the first one that opens."""
    for port in serial.tools.list_ports.comports():
        try:
            ser = serial.Serial(port.device, baud, timeout=1)
            time.sleep(2)  # let the Arduino reset after the port opens
            print(f"Connected to {port.device}, {port.manufacturer} - {port.product}")
            return ser
        except Exception as e:
            print(f"Could not connect to {port.device}, {port.manufacturer} - {port.product}: {e}")
    return None


def apply_deadzone(value, deadzone=DEADZONE):
    return 0.0 if abs(value) < deadzone else value


class MotorLink:
    """Wraps the serial connection and enforces the forward/reverse split."""

    def __init__(self, ser):
        self.ser = ser
        self.motor_speed_cap = SPEED_FULL

    def send_raw(self, motor_index, speed_0_to_1):
        speed_0_to_1 = max(min(speed_0_to_1, 1.0), 0.0)
        if self.ser and self.ser.is_open:
            command = f"{motor_index},{int(speed_0_to_1 * self.motor_speed_cap)}\n"
            self.ser.write(command.encode())

    def send_bidirectional(self, fwd_index, rev_index, signed_value):
        """signed_value in [-1, 1]; positive drives fwd_index, negative drives rev_index."""
        self.send_raw(fwd_index, max(signed_value, 0.0))
        self.send_raw(rev_index, max(-signed_value, 0.0))

    def stop_all(self):
        self.send_raw(ALL_STOP, 0)
        for idx in ALL_MOTOR_INDICES:
            self.send_raw(idx, 0)


def main():
    pygame.init()
    pygame.joystick.init()

    if pygame.joystick.get_count() == 0:
        print("Error: No Controller is connected!")
        pygame.quit()
        sys.exit(1)

    print("Using controller 0")
    controller = pygame.joystick.Joystick(0)
    controller.init()
    print(f"Controller Name: {controller.get_name()}")
    print(f"Buttons: {controller.get_numbuttons()}, Axis: {controller.get_numaxes()}")

    ser = find_serial_port(BAUD)
    if not ser:
        print("No serial port found")
        pygame.quit()
        sys.exit(1)

    link = MotorLink(ser)

    try:
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return

                if event.type == pygame.JOYBUTTONDOWN:
                    if event.button == 3:  # TRIANGLE
                        link.motor_speed_cap = SPEED_FULL
                        print("Speed: FULL")
                    elif event.button == 0:  # CROSS
                        link.motor_speed_cap = SPEED_SLOW
                        print("Speed: SLOW")

            lh = apply_deadzone(controller.get_axis(0))    # left stick horizontal (turning)
            rv = -apply_deadzone(controller.get_axis(3))   # right stick vertical (forward/back)
            lt = (controller.get_axis(4) + 1) / 2          # left trigger  0..1
            rt = (controller.get_axis(5) + 1) / 2          # right trigger 0..1

            # Up / down, driven directly by the triggers.
            # rt and lt are independent 0..1 inputs (not a signed pair),
            # so each channel is sent on its own rather than through
            # send_bidirectional, which would overwrite one with the other.
            link.send_raw(LIFT1_FWD, rt)
            link.send_raw(LIFT2_FWD, rt)
            link.send_raw(LIFT1_REV, lt)
            link.send_raw(LIFT2_REV, lt)

            # Forward/back off the right stick, turning off the left stick
            right_motor = rv - lh
            left_motor = rv + lh
            link.send_bidirectional(RIGHT_FWD, RIGHT_REV, right_motor)
            link.send_bidirectional(LEFT_FWD, LEFT_REV, left_motor)

            time.sleep(0.05)

    except KeyboardInterrupt:
        print("\nStopped by user")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
    finally:
        link.stop_all()
        if ser and ser.is_open:
            ser.close()
        pygame.quit()
        print("Program exited correctly")


if __name__ == "__main__":
    main()
