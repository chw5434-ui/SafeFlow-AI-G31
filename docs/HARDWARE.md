# Hardware: parts, wiring, device code (G31)

Owner: Jeong Hyeonwoo. The configuration below is the one demonstrated on 9 Dec 2026: the model runs on
a laptop, and an Arduino Uno drives five LEDs over USB serial.

![Wiring diagram](wiring_diagram.png)

## Parts list

| Part | Qty | Note |
|---|---:|---|
| Laptop, Windows / macOS / Linux, Python 3.11 or 3.12 | 1 | runs `run.py`: features, Random Forest inference, decision logic |
| Arduino Uno R3 (or compatible) | 1 | runs `arduino/g31_traffic_light/g31_traffic_light.ino` |
| USB A-to-B cable | 1 | serial data at 9600 baud and 5 V power for the Uno |
| LED 5 mm, red | 2 | vehicle red, pedestrian red |
| LED 5 mm, yellow | 1 | vehicle yellow |
| LED 5 mm, green | 2 | vehicle green, pedestrian green |
| Resistor 330 Ω | 5 | one per LED, under 10 mA per LED at 5 V |
| Breadboard, half size | 1 | common GND on the − rail |
| Male-to-male jumper wires | about 10 | |

## Wiring

| Uno pin | LED | Path |
|---|---|---|
| D8 | vehicle red | D8 → 330 Ω → LED + (long leg) → LED − → GND rail |
| D9 | vehicle yellow | same |
| D10 | vehicle green | same |
| D11 | pedestrian red | same |
| D12 | pedestrian green | same |
| GND | GND rail | one wire from any Uno GND pin to the breadboard − rail |

## Run

1. Upload `arduino/g31_traffic_light/g31_traffic_light.ino` with the Arduino IDE, then close its Serial Monitor.
2. Find the port: Windows Device Manager → Ports (COM3, COM4 …); macOS `/dev/cu.usbmodem*`; Linux `/dev/ttyACM0`.
3. Wiring test without the dashboard: `python -m g31sim.hardware --port COM3 --test`.
   Expected: G → Y → R → W → R → G, then about 2 s later the vehicle red LED flashes (fail-safe).
4. Run the system: `python run.py --arduino COM3`.

## Device protocol and safety rules (enforced by the firmware, not by the model)

The laptop sends one character per state and repeats it every 0.5 s as a heartbeat:
`G` vehicle green / pedestrian red, `Y` vehicle yellow, `R` all red, `W` vehicle red / pedestrian green.

| Rule | Behaviour |
|---|---|
| Interlock | both greens are switched off before any new state is shown; vehicle green and pedestrian green are never on together |
| All-red before green | `G` or `W` is accepted only after at least 0.9 s of all-red; `Y` only from `G`; `R` always |
| Rejected command | the firmware keeps its state and prints `REJECT transition` |
| Fail-safe | no command for 2 s → pedestrian red, vehicle red flashing; only an `R` command releases it |

Limitation: the Uno takes its power from the same USB cable, so pulling the cable switches the LEDs
off rather than showing the flashing fail-safe. The fail-safe covers a stopped program or a lost data
link. A real signal head would need its own power supply (see `measurement/failure_case_log_draft.csv`, F14).

## Where inference runs

On the laptop (`run.py` → `g31sim/group_live.py` → `g31sim/control.py`). The Arduino holds no model; it
executes the safety rules above. A Raspberry Pi GPIO variant (written on 9 Dec) was not part of the demonstrated
configuration and is not in this release.
