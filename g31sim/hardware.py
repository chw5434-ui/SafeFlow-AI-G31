"""Link from the simulation (on the computer) to the Arduino LED traffic lights.

Protocol (USB serial, 9600 baud): one character per line
    G = vehicle GREEN,  pedestrian RED
    Y = vehicle YELLOW, pedestrian RED
    R = vehicle RED,    pedestrian RED      (all-red clearance)
    W = vehicle RED,    pedestrian GREEN    (walk / protection time)
The state is re-sent every 0.5 s as a heartbeat; if the Arduino hears nothing
for 2 s it goes to a fail-safe (vehicle red flashing, pedestrian red).

Test the wiring without the simulation:
    python -m g31sim.hardware --port COM3 --test        (Windows)
    python -m g31sim.hardware --port /dev/ttyACM0 --test  (Linux / macOS: /dev/cu.usbmodem*)
"""
from __future__ import annotations

import argparse
import time

VALID = set("GYRW")
NAMES = {"G": "vehicle GREEN / ped RED", "Y": "vehicle YELLOW / ped RED",
         "R": "ALL RED", "W": "vehicle RED / ped GREEN (WALK)"}


class ConsoleLights:
    """Stand-in when no Arduino is attached: prints each signal change."""

    def __init__(self, verbose=True):
        self.last = None
        self.verbose = verbose

    def send(self, code: str):
        assert code in VALID
        if code != self.last and self.verbose:
            print(f"[LED] {code}  {NAMES[code]}")
        self.last = code

    def close(self):
        pass


class ArduinoLights:
    HEARTBEAT_S = 0.5

    def __init__(self, port: str, baud: int = 9600):
        try:
            import serial  # pyserial
        except ImportError as e:
            raise SystemExit("pyserial is missing:  pip install pyserial") from e
        self.ser = serial.Serial(port, baud, timeout=0)
        time.sleep(2.0)                 # Uno resets when the port opens
        self.ser.reset_input_buffer()
        self.ser.write(b"R\n")          # firmware starts in fail-safe; R releases it
        time.sleep(0.2)
        self.last, self.last_sent = "R", time.monotonic()
        print(f"[LED] connected to Arduino on {port}")

    def send(self, code: str):
        assert code in VALID
        now = time.monotonic()
        changed = code != self.last
        if changed or now - self.last_sent >= self.HEARTBEAT_S:
            self.ser.write(f"{code}\n".encode())
            self.last, self.last_sent = code, now
            if changed:
                print(f"[LED] {code}  {NAMES[code]}")
        # echo anything the Arduino reports (e.g. 'FAILSAFE', 'REJECT W')
        line = self.ser.readline().decode(errors="ignore").strip()
        if line:
            print(f"[Arduino] {line}")

    def close(self):
        try:
            self.ser.write(b"R\n")
            self.ser.close()
        except Exception:
            pass


def open_lights(port: str | None, verbose=True):
    return ArduinoLights(port) if port else ConsoleLights(verbose)


def wiring_test(port):
    lights = open_lights(port)
    seq = [("G", 4), ("Y", 3), ("R", 1), ("W", 6), ("R", 1), ("G", 3)]
    try:
        for code, secs in seq:
            print(f"-> {code}: {NAMES[code]} for {secs} s")
            end = time.monotonic() + secs
            while time.monotonic() < end:
                lights.send(code)
                time.sleep(0.1)
        print("-> stopping heartbeat: Arduino should enter fail-safe in ~2 s")
        time.sleep(4)
    finally:
        lights.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port, e.g. COM3 or /dev/ttyACM0 (omit = console only)")
    ap.add_argument("--test", action="store_true", help="cycle through every signal state")
    a = ap.parse_args()
    if a.test:
        wiring_test(a.port)
    else:
        ap.print_help()
