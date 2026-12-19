# AI Electronic Components Tester (COE2026-15)

**Is this component good or faulty?** An ESP32-based V-I curve tracer drives the part with a
sine wave and records the voltage-current loop it traces, its **V-I signature**. A
machine-learning model then decides **GOOD / FAULTY** whatever the part's value, and also
names the part type and flags anomalies.

![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![ESP32](https://img.shields.io/badge/ESP32-Arduino%20core%203.x-E7352C?logo=espressif&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Random%20Forest-F7931E?logo=scikitlearn&logoColor=white)
![Real captures](https://img.shields.io/badge/real%20captures-52%2F52%20correct-1b7f3b)
[![tests](https://github.com/Kearsworth/VI_Curve_Tracer_Project/actions/workflows/tests.yml/badge.svg)](https://github.com/Kearsworth/VI_Curve_Tracer_Project/actions/workflows/tests.yml)

<p align="center">
  <img src="docs/images/case1_breadboard.jpg" width="720" alt="The Case 1 front end on a breadboard">
  <br>
  <em>The front end we built on a breadboard: OPA4134PA quad op-amp (left), DD1718PA ±15 V
  module (centre), ESP32 DevKit (back).</em>
</p>

> **New here (human or AI)?** Read [`CLAUDE.md`](CLAUDE.md) first, then [`docs/`](docs/).

## Real signatures from the board

![Real V-I signatures and the model's verdicts](docs/images/real_signatures.png)

Each panel is a real capture from [`hardware/captures/`](hardware/captures/). It goes through
the same calibrate → features → verify path the model was trained with. The model gets all 53 scored
labelled captures right (`python3 hardware/eval_real.py`). Figure:
`python3 hardware/plot_real_signatures.py`.

## How it works

```mermaid
flowchart LR
  subgraph ESP32["ESP32 — one chip, two cores"]
    DAC["core 0: DAC sine<br/>1 kHz … 1 Hz"]
    ADC["core 1: ADC (DMA)<br/>node A · node B · GPIO32 reference"]
  end
  DAC -- "0–3.3 V" --> AMP["ch A: difference amp<br/>×5.92 → up to ±10 V"]
  AMP --> NA(("node A")) --> DUT["DUT"] --> NB(("node B")) --> RR["Rr<br/>220 Ω / 1k / 10k / 100k"] --> GND["GND"]
  NA --> FC["ch C follower + divider"] --> ADC
  NB --> FD["ch D follower + divider"] --> ADC
  ADC -- "USB serial (CSV bursts)" --> PC["PC: reader → calibrate → features → Random Forest<br/>+ range check (autorange.judge)"]
  PC --> OUT{{"GOOD / FAULTY / OUT_OF_RANGE / REVIEW<br/>+ value, type, anomaly"}}
```

- **Both ends of the DUT are measured.** The ADC reads node A and node B, so
  V<sub>DUT</sub> = V<sub>A</sub> − V<sub>B</sub> and I = V<sub>B</sub> / Rr. Errors in the
  drive amplifier's gain and offset don't reach the result.
- **The phase comes from the drive.** Both cores share one hardware clock, so every sample is
  labelled with the drive phase. No sync wire is needed.
- **Any value, auto-ranged.** [`hardware/autorange.py`](hardware/autorange.py) picks the drive
  frequency and Rr for each part so that |Z| ≈ Rr. It uses the same rule the training data is
  generated with.
- **Offset drift is cancelled.** A reference divider on GPIO32 is read after every burst. Any
  drift of the ADC offsets since the zero-cal is subtracted automatically.
- **It says when it can't judge.** If |Z|/Rr falls outside what the model was trained on (0.25–4),
  the tester answers **OUT_OF_RANGE** with the measured value, instead of guessing FAULTY.
  Example: a good 10 Ω or 1 MΩ resistor.
- **It says when it isn't sure.** If the model's probability of FAULTY is between 0.3 and 0.7,
  the tester answers **REVIEW** (check this part by hand). On unseen synthetic data that sends
  0.7 % of parts to review and catches 12 of the model's 21 mistakes.
- **The model:** 360 points indexed by drive phase, then 14 interpretable features, then a
  Random Forest (health, type) and an Isolation Forest (anomaly). The reasons are in
  [`docs/DESIGN.md`](docs/DESIGN.md).

### OPA4134PA: one chip, four jobs

![OPA4134PA pinout and how Case 1 uses each channel](docs/images/opa4134_pinout.svg)

One quad op-amp does all four jobs, powered from ±15 V:
- channel A drives the DUT;
- channel B holds the 1.65 V reference;
- channels C and D copy node A and node B to the ADC without loading them.

### DD1718PA: ±15 V from the USB 5 V

<img src="docs/images/dd1718pa_back.jpg" width="230" align="right" alt="DD1718PA module, back side: -Vo, GND, +Vo, GND, VIN">

- **VIN** comes from the ESP32's 5 V (VIN pin) through a 1N5819 Schottky, which blocks
  reverse current. It reads 4.28 V after the diode.
- **+Vo / −Vo** feed op-amp pins 4 and 11. The module is set for ±15 V: it measured
  +15.37 V / −15.98 V unloaded and −15.48 V with the op-amp in. The OPA4134 is rated to ±18 V.
- It switches at ~400 kHz. Each rail therefore gets 0.1 µF right at the op-amp pins, and the
  ADC inputs have a small RC filter (C5/C6).
- All grounds (module, op-amp, ESP32) meet at one point.

<br clear="right">

### Schematic

![Case 1 analog front end schematic](docs/images/case1_schematic.png)

Values measured on the built board are shown in brackets. Wiring and the 7-step power-up
checks are in [`docs/CASE1_WIRING.md`](docs/CASE1_WIRING.md). The parts list and gain
reasoning are in [`docs/BOM.md`](docs/BOM.md).

## Results so far

| | |
|---|---|
| **Real captures** (`hardware/captures/`) | 53/53 verdicts correct (33 good, 20 faulty). This is a development set, not a held-out test: synth's board model was tuned on these captures. With 53 parts all right, the 95 % interval of the accuracy is 93–100 % (good 90–100 %, faulty 84–100 %); a held-out set is planned ([`docs/PLAN.md`](docs/PLAN.md)). Good: 24 kit resistors 100 Ω – 300 kΩ plus 988 Ω and 2k‖2k (28 captures), 0.1 µF ceramic, 1N4148, LED. Faulty: open, short, reversed diode, reversed LED, leaky C, high-ESR C, degraded diode and LED, built at several severities; 1 nF + 47 kΩ (high ESR, auto-ranged to Rr 100k) |
| **Measuring known parts** | 24 resistors of a 1 % kit, 100 Ω – 300 kΩ, auto-ranged: within ±1.5 % of a multimeter. 0.1 µF ceramic → 97–101 nF |
| **Outside the range** | Good 10 Ω, 47 Ω, 470 kΩ and 1 MΩ resistors → OUT_OF_RANGE with the measured value. Open and short → FAULTY |
| **Synthetic set the model never saw** (any value, measured board noise: `python3 vi_ml/eval_synth.py`) | health 99.7 % (good parts called GOOD 99.7 %), type 100 % on good parts, anomaly ROC-AUC 0.85. REVIEW band 0.3–0.7: 0.7 % of parts, 99.9 % right on the rest |
| **End to end through the tester's ranging** (noisy readings at every step: `python3 hardware/eval_flow.py`) | good R, C, L called GOOD 99.5 %; high-ESR C 98.6 % and high-DCR L 100 % FAULTY, leaky C 92 % (7 % REVIEW). Started from the jumper's other positions (`--start 220` / `100000`): good R, C, L 99.5–100 %. Diodes, LEDs and Zeners (`--only nonlinear`) end at 1 kHz with Rr 1k from any start: right 95.5–100 % per class, at most 1 % wrong, the rest REVIEW |

Still open:
- The weakest classes on synthetic data are degraded LED and leaky C (~98 %); every soft fault
  is ≥ 98 % and hard faults (open, short) 100 %. A capacitor or inductor whose loss swamps its
  reactance at the test frequency reads as a resistor: the tester reports a good R with its value.
  Shorted-turn inductors that drop to a few mH are below the board's range (OUT_OF_RANGE).
- Not tried on real parts yet: inductors, Zeners and electrolytic capacitors. Electrolytics need
  a lower drive amplitude or a DC bias, which the board doesn't have yet.
- Values read 0.65 % low at 333 Hz. The 1 kHz error was the firmware's V/I alignment, and the
  reader now corrects it ([`docs/research/2026-12-02_adc_error.md`](docs/research/2026-12-02_adc_error.md)).

The live task list is in [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Quick start

No hardware needed:

```bash
pip install -r requirements.txt    # or requirements-lock.txt: the exact versions CI and the board use
cd vi_ml && python3 demo.py        # train + save the models, try a few samples
cd .. && pytest -q                 # invariant tests (347)
python3 hardware/eval_real.py      # the model on the labelled real captures
python3 hardware/demo_replay.py    # step through the real captures: the tester's screen, no board
python3 vi_ml/eval_synth.py        # the synthetic numbers above (~1 min)
python3 hardware/eval_flow.py      # every part type end to end through the tester's ranging (~4 min)
```

With the board:
1. Flash [`firmware/esp32/case1/case1_frontend_mf`](firmware/esp32/case1/case1_frontend_mf)
   to an ESP32 DevKit V1 (board "DOIT ESP32 DEVKIT V1", esp32 Arduino core 3.x), e.g.
   `arduino-cli compile --fqbn esp32:esp32:esp32doit-devkit-v1 <sketch folder>`, then
   `arduino-cli upload -p <port>` with the same FQBN and folder.
2. Run `python3 hardware/autorange.py --rr <ohm>`, with the Rr the jumper is on now. It
   measures the part in the DUT spot, picks the frequency and Rr, and prints the value and
   the verdict.

The zero-cal and the full bring-up are described in [`docs/CASE1_WIRING.md`](docs/CASE1_WIRING.md).
`autorange.py` and `collect.py` read the zero-cal (a capture with no DUT) from `--zero FILE`,
or by default from `tools/zero_capture.txt` in the authors' local workspace, which isn't in this
repo. Without one, `autorange.py` runs without the offset correction and `collect.py` stops.
This board's zero-cal is `hardware/captures/2026-12-01_mf1k_zero_ref_noDUT_1nF.txt`: copy it to
`tools/zero_capture.txt`. From a fresh clone on Windows, with no tmux and no `tools/` folder, the
steps are in [`docs/RUN_ON_WINDOWS.md`](docs/RUN_ON_WINDOWS.md) (Thai).

## Repository layout

```text
vi_ml/            ML pipeline: synth · calibrate · features · train · verify · demo · eval_synth
hardware/         reader.py (serial → raw dict) · autorange.py (auto-range + final answer)
                  collect.py (guided batch capture) · eval_real.py · plot_real_signatures.py
                  demo_replay.py (real captures, no board needed) · demo_r.py · adc_check.py
                  live demos from the two-board days
  captures/       labelled real captures + labels.csv
  sim/            circuit checks: ngspice/Falstad, breadboard layout and schematic generators
firmware/esp32/   case1/ (the board in use) · dual_core/ · loopback/ · standalone/ · dual_board/ (retired)
tests/            invariant tests (pytest)
docs/             DESIGN · DATA_CONTRACT · ROADMAP · CASE1_WIRING · BOM · PIPELINE_EXPLAINED
                  LITERATURE · STANDALONE_TESTER_PLAN · DAC_ADC_MATH_TH · WORKING_WITH_CLAUDE
```

GitHub's language bar shows about 72 % Python because it counts bytes of source code. All the
PC-side code is Python: the ML pipeline, the reader, auto-range, the circuit generators and the
tests. The firmware is the 11 `.ino` sketches, which GitHub counts as C++ (about 26 %). It
doesn't count captures, docs or images.
