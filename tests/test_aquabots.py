import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import aquabots as a  # noqa: E402


class Pad:
    def __init__(self, **axes):
        self.axes = [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]
        for name, value in axes.items():
            self.axes[getattr(a, "AXIS_" + name)] = value

    def get_axis(self, i):
        return self.axes[i]

    def get_numaxes(self):
        return len(self.axes)

    def get_instance_id(self):
        return 7

    def get_name(self):
        return "pad"

    def init(self):
        pass


class Port:
    def __init__(self):
        self.lines, self.closed, self.broken = [], False, False

    def write(self, data):
        if self.broken:
            raise OSError("unplugged")
        self.lines.append(data.decode().strip())

    def flush(self):
        pass

    def close(self):
        self.closed = True

    def take(self):
        out, self.lines = self.lines, []
        return out


@pytest.fixture
def rig():
    t = NS(now=0.0, port=Port(), opened=0)

    def open_port():
        t.opened += 1
        return t.port
    t.link = a.MotorLink(open_port, clock=lambda: t.now)
    return t


def test_only_the_direction_in_use_is_sent_and_only_changes(rig):
    rig.link.send({"left": 1.0})
    assert rig.port.take() == ["8,255"]
    rig.link.send({"left": 1.0})
    assert rig.port.take() == []
    rig.link.send({"left": -0.5})
    assert rig.port.take() == ["7,127"]
    rig.link.send({"left": 0})
    assert rig.port.take() == ["8,0", "7,0"]


def test_repeats_before_the_watchdog_and_fits_the_baud_rate(rig):
    sent = 0
    full = {"left": -1, "right": -1, "lift1": -1, "lift2": -1}
    for i in range(20):
        rig.now = i * a.LOOP_SECONDS
        rig.link.send(full)
        sent += sum(len(x) + 1 for x in rig.port.take())
    assert sent <= a.BAUD / 10 / 2
    assert a.KEEPALIVE_SECONDS * 2 < 0.75


def test_worst_case_still_fits_the_baud_rate(rig):
    sent = 0
    for i in range(20):
        rig.now = i * a.LOOP_SECONDS
        rig.link.send(dict.fromkeys(a.MOTORS, 0.5 + i / 100))
        sent += sum(len(x) + 1 for x in rig.port.take())
    assert sent <= a.BAUD / 10


def test_untouched_triggers_do_nothing():
    for scheme in (a.current_scheme, a.original_scheme):
        assert set(scheme(Pad(LT=0.0, RT=0.0), a.Triggers()).values()) == {0.0}
    t = a.Triggers()
    pad = Pad(RT=0.5)
    assert a.current_scheme(pad, t)["left"] == 0.75
    pad.axes[a.AXIS_RT] = 0.0   # really half pressed now
    assert a.current_scheme(pad, t)["left"] == 0.5


def test_controls():
    def go(scheme, **axes):
        return {k: round(v, 2) for k, v in scheme(Pad(**axes), a.Triggers()).items()}
    assert go(a.current_scheme, RT=1.0) == {"left": 1, "right": 1, "lift1": 0, "lift2": 0}
    assert go(a.current_scheme, LT=1.0)["left"] == -1
    assert go(a.current_scheme, RX=1.0) == {"left": 1, "right": -1, "lift1": 0, "lift2": 0}
    assert go(a.current_scheme, LY=-1.0) == {"left": 0, "right": 0, "lift1": 1, "lift2": 1}
    assert go(a.original_scheme, RT=1.0) == {"left": 0, "right": 0, "lift1": 1, "lift2": 1}
    assert go(a.original_scheme, LT=1.0)["lift1"] == -1
    assert go(a.original_scheme, RY=-1.0)["right"] == 1
    assert go(a.original_scheme, LX=-1.0) == {"left": -1, "right": 1, "lift1": 0, "lift2": 0}
    assert go(a.current_scheme, RX=0.1)["left"] == 0


def test_turning_at_full_speed_still_turns():
    p = a.drive(1, 0.5, 0)
    assert p["left"] == 1 and p["right"] == pytest.approx(1 / 3)


PG = NS(QUIT=1, JOYDEVICEREMOVED=2, JOYDEVICEADDED=3, JOYBUTTONDOWN=4)


def play(rig, pad, *frames, new_pad=None):
    """Runs one loop for each list of events, then quits."""
    frames = iter([*frames, [NS(type=PG.QUIT)]])
    pg = NS(**vars(PG), event=NS(get=lambda: next(frames)),
            joystick=NS(get_count=lambda: 1 if new_pad else 0, Joystick=lambda i: new_pad))

    def sleep(s):
        rig.now += s
        rig.log.append(rig.port.take())
    rig.log = []
    a.run(pg, rig.link, a.current_scheme, pad, sleep=sleep)
    return rig.log


def test_a_lost_controller_stops_the_motors(rig):
    log = play(rig, Pad(RT=1.0), [], [NS(type=PG.JOYDEVICEREMOVED, instance_id=7)], [],
               [NS(type=PG.JOYDEVICEADDED)], new_pad=Pad(LT=1.0))
    assert "8,255" in log[0]
    assert log[1:3] == [["0,0"], []]
    assert "7,255" in log[3]


def test_slow_and_full(rig):
    log = play(rig, Pad(RT=1.0), [NS(type=PG.JOYBUTTONDOWN, button=a.CROSS)],
               [NS(type=PG.JOYBUTTONDOWN, button=a.TRIANGLE)])
    assert "8,100" in log[0] and "8,255" in log[1]


def test_a_lost_arduino_is_opened_again(rig):
    rig.link.send({"left": 1})
    rig.port.broken = True
    rig.now = 1
    rig.link.send({"left": 1})
    assert rig.port.closed and rig.link.ser is None
    rig.port = Port()
    rig.link.send({"left": 1})
    assert rig.opened == 1          # not straight away
    rig.now = 4
    rig.link.send({"left": 1})
    assert rig.port.take() == ["8,255"]


def test_closing_stops_and_never_raises(rig):
    rig.link.close()
    assert rig.port.lines == ["0,0"] and rig.port.closed
    rig.link.close()


def test_only_boards_like_an_arduino_are_opened():
    ports = [NS(vid=None, manufacturer=None, description="Bluetooth"), NS(vid=0x1A86, manufacturer="wch", description="CH340"),
             NS(vid=1, manufacturer="Arduino LLC", description="Mega")]
    assert a.arduino_ports(ports) == ports[1:]


def test_the_sketch(tmp_path):
    exe = tmp_path / "sketch"
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-o", exe, ROOT / "tests" / "sketch_test.cpp"], check=True)
    done = subprocess.run([exe], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
