# CLAUDE.md — AI Electronic Components Tester (COE2026-15)

> This file is read automatically by Claude Code at the start of a session.
> It is the single source of truth for how this project works. Read it fully
> before making changes. `docs/` holds the deeper detail.

## 1. What this project is (one paragraph)

A senior project that decides whether an electronic component is **good or faulty**
from its **V-I signature** (the voltage-current loop a component traces when driven
by a sine wave). A hardware "V-I curve tracer" captures the loop; a **machine-learning
software pipeline** turns that loop into a fixed set of numbers and classifies it.
This repo holds both: the ESP32 firmware, and the PC side in Python (ML pipeline, serial
reader, auto-range, tests), which is most of the code.

## 2. Current status (read this — it changes what is safe to assume)

A 60-second summary; `docs/ROADMAP.md` is the source of truth. **Phase A is done in its Case 1
form; Phase B (real data) is under way.**

- **Board: the Case 1 front end, built 2026-11-26/27** (`docs/CASE1_WIRING.md` has the wiring and
  every measurement, `docs/BOM.md` the parts). One OPA4134PA on ±15 V from a DD1718PA: ch A turns
  the DAC into the drive (gain 5.92), ch B buffers V_REF, ch C/D follow node A / node B into
  dividers to GPIO34/35. DUT from node A to node B, Rr from node B to GND, picked by a jumper:
  220 Ω / 1k / 10k / 100k (217.6 / 1022 / 10290 / 101300 Ω in circuit). ADC input filter C5/C6 = 1 nF
  since 2026-12-01.
- **Firmware: `firmware/esp32/case1/case1_frontend_mf`.** Core 0 drives the DAC, core 1 reads the
  ADC by DMA; drive 1 kHz … 1 Hz (`f <hz>`), 50 points per cycle, A ≈ 4.66 V. After each burst it
  reads a GPIO32 offset reference that `reader.py` uses to cancel ADC offset drift.
- **PC: `hardware/reader.py` → the unchanged ML pipeline.** `hardware/autorange.py` picks frequency
  and Rr with `synth.tester_range`, the same function synth trains with (`autorange.auto_flow`):
  1. a 1 kHz probe, taken again at Rr 1k (where synth starts) unless it reads clean and in range
     where the jumper was left;
  2. extrapolate, then plan;
  3. a 1 Hz check if it looks like a short;
  4. re-plan from a reading outside |Z|/Rr 0.5–2.

  A diode/LED/Zener, at the probe or on the way, is measured at 1 kHz with Rr 1k (harmonics seen
  only in a small current, |Z|/Rr above 4, must show again there, or the part is ranged).
  Then `autorange.judge` gives the final answer: the model's verdict, FAULTY for open/short,
  OUT_OF_RANGE when |Z|/Rr is outside 0.25–4, or REVIEW when the model's p_faulty is 0.3–0.7
  (since 2026-11-30; 0.7 % of unseen synthetic parts).
- **ML: trained on synthetic data only** (14,400 samples since 2026-11-28): any value of
  R/C/L/D/LED/Zener, the tester's own ranging flow, measured board imperfections, 14 features.
- **Synthetic results:** on 7,200 unseen synthetic samples (`python3 vi_ml/eval_synth.py`):
  health 99.7 % (good called GOOD 99.7 %), type 100 % on good parts, anomaly ROC-AUC 0.85.
- **End to end:** through the ranging flow with noisy readings (`python3 hardware/eval_flow.py`,
  which runs `autorange.auto_flow`, the board's own code), good R/C/L are GOOD 99.5–100 % from any
  starting jumper position. Diodes, LEDs and Zeners (`--only nonlinear`) all end at 1 kHz with
  Rr 1k from any start: right 95.5–100 % per class, at most 1 % wrong, the rest REVIEW (since
  2026-12-10).
- **Audit:** synth was audited, then cross-reviewed by Gemini, on 2026-12-02 (`docs/ROADMAP.md`
  Phase C):
  - every label is visible where the tester measures;
  - the board model is re-measured;
  - the Zener comes from its datasheet;
  - `off_slope` and `knee_V` are fixed.
- **Real data: `python3 hardware/eval_real.py` → 53/53** (24 kit resistors 100 Ω–300 kΩ, C,
  diode, LED; open, short, reversed, graded soft faults; 1 nF + 47 kΩ from the 2026-12-03 board check). Lock-in values are within ±1.5 % of a
  multimeter. These captures are a **development set**: synth's board model was tuned on them, so
  53/53 is not a held-out result (95 % interval 93–100 %). The held-out plan is `docs/PLAN.md` §8.
- **Open:**
  - Values read −0.65 % at 333 Hz. The 1 kHz error was the firmware's trapezoid alignment, and
    `reader.py` undoes it now; the 333 Hz cause is in `docs/research/2026-12-02_adc_error.md`.
  - The MCP3208 arrived (not wired).
  - Drift correction is checked over 2 minutes only.
  - No real L, Zener or electrolytic yet.
  - Weakest classes are in §7.

## 3. Architecture & data flow

```
[ESP32]  DAC ─ drive sine ─► [Case 1 front end + DUT] ─ node A, node B ─► ADC ─USB─► [PC / Python]
                                                                                        │
   hardware/reader.py: counts → volts, V = V_A − V_B, I = V_B / Rr, measured A          ▼
   raw {v, i, phase, A, Rr}
        │  calibrate.py   → resample to 360 points (1 per drive-phase degree) + normalize
        ▼
   signature  (360 × 2 array)
        │  features.py    → 14 interpretable geometric/electrical features
        ▼
   feature vector (14,)
        │  train.py (offline)  → fits Random Forest + Isolation Forest, saves to models/
        │  verify.py (online)  → loads models, predicts
        ▼
   verdict:  GOOD / FAULTY  (+ confidence, detected type, anomaly flag)
        │  hardware/autorange.judge → open/short and range check from the lock-in |Z|
        ▼
   final answer:  GOOD / FAULTY / OUT_OF_RANGE / REVIEW  (+ measured value)
```

**Golden rule:** the *same* `calibrate` + `features` code runs at training time and at
inference time. If you change one, it must stay identical for both, or predictions break.
`verify.py` refuses models whose stored `features.extractor_id()` (a fingerprint of `calibrate.py` +
`features.py`) differs from the code's: after changing either, retrain (`python3 vi_ml/train.py`).

## 4. Directory map

```
vi_ml/            The ML pipeline (Python; run from inside this folder or by path)
  synth.py        Synthetic signatures: 6 component types, good + faulty, any value, board model
  calibrate.py    raw dict → 360-point normalized signature   (Periodic Resampling)
  features.py     signature → 14-feature vector
  train.py        build dataset → train 3 models → save to models/*.joblib
  verify.py       load models → verify(raw) → {type, verdict, confidence, anomaly}
  demo.py         end-to-end: train then verify a few fresh samples
  eval_synth.py   the synthetic numbers the docs quote, on a set the models never saw
  compare_models.py  health classifier benchmark: RF vs SVM vs MLP vs gradient boosting
  plot_signatures.py  renders the 6-component good-vs-faulty figure
  models/         trained models land here (git-ignored)
tests/            pytest tests that encode the invariants (run these after changes!)
hardware/         PC side of the board: reader.py (serial frames → raw dict, zero-cal, drift
                  correction), autorange.py (frequency + Rr per part; judge() = final answer),
                  collect.py (guided batch capture), eval_real.py (model on the labelled real
                  captures), eval_flow.py (every part type through the ranging flow with noisy readings), plot_real_signatures.py (README figure), demo_replay.py (steps
                  through the real captures with the full pipeline: the demo without the board),
                  same_pin.py + drift_run.py (the next bench tests, docs/NEXT_BOARD_SESSION.md),
                  heldout.py (freeze the tester, capture the held-out parts blind, score them:
                  docs/PLAN.md section 8),
                  demo_r.py, adc_check.py, and the two-board-era live demos
  captures/       labelled real Case 1 captures + labels.csv (also run by
                  tests/test_real_captures.py; how to add one: captures/README.md)
  sim/            ngspice/Falstad checks, breadboard layout + schematic generators
firmware/esp32/   case1/ = the board in use: case1_frontend_mf (current), case1_frontend_1k and
                  case1_frontend (fallbacks); dual_core/ and loopback/ (bring-up), standalone/
                  (±5 V plan, not built), dual_board/ (retired). Index: firmware/esp32/README.md
tools/            the owner's local tmux workspace (upload.sh, zero_capture.txt, board.log, ...):
                  git-ignored, except board_page.py, show_last.py and live_dashboard.py (the board
                  pane and its screens, tracked for Windows users: docs/RUN_ON_WINDOWS.md section 9)
CONTEXT.md        glossary for hardware terms (node A/B, Rr, zero-cal, burst, ...) — read
                  before using these terms loosely
docs/             DESIGN.md (the "why"), DATA_CONTRACT.md (formats), ROADMAP.md (tasks,
                  the actual source of truth for status), CASE1_WIRING.md (the build and
                  every measurement, in Thai), LITERATURE.md (model-choice check),
                  research/ (side investigations, not scheduled tasks)
```

## 5. How to run

```bash
cd vi_ml
pip install -r ../requirements.txt          # numpy scipy scikit-learn joblib matplotlib pytest pyserial
                                            # (exact versions of CI and the board: ../requirements-lock.txt)
python3 demo.py                             # train + test end-to-end (prints accuracy)
python3 train.py                            # train and save models/*.joblib
python3 verify.py                           # inference demo on fresh samples

# from repo root:
pytest -q                                   # run the invariant tests (do this after edits)
python3 hardware/eval_real.py               # the model on the labelled real captures
python3 hardware/demo_replay.py             # step through real captures: the tester without the board
python3 vi_ml/eval_synth.py                 # synthetic numbers on an unseen set (~1 min)
python3 hardware/eval_flow.py               # every part type end to end through the tester's ranging (~4 min)
```

## 6. Key design decisions — DO NOT silently undo these

These were made deliberately and validated. If you think one should change, explain
why and ask first. (Full reasoning in `docs/DESIGN.md`.)

1. **Classification, not regression.** Output is a label (good/faulty, or type), not a
   value. Don't turn it into a regressor.
2. **360 points, indexed by DRIVE PHASE (not geometric angle).** Drive phase (ωt) is
   single-valued so it works for diodes/lines where a geometric angle is multi-valued.
   Ablation showed accuracy is flat from ~30 to 720 points, so 360 is generous, not
   arbitrary. Don't switch to geometric-angle indexing.
3. **Common-factor normalization, NOT per-axis min-max.** We divide V and I by fixed
   constants (drive amplitude A, and Rr) so the V/I ratio is preserved. Per-axis
   min-max would stretch every signature to fill the frame and erase the value
   differences we need to detect faults. Never normalize each axis independently.
4. **Random Forest is the main model** (accurate on small data, low-tuning, explainable
   via feature importance). Isolation Forest is the anomaly path (trained on good only).
   RMS-distance is a no-training baseline. PyTorch is reserved for FUTURE deep learning
   (1D-CNN/Siamese) — it is NOT used yet; don't add it to the runtime path.
   **Caveat (2026-09-14):** the literature citation backing "RF beats SVM/KNN" couldn't be
   verified, and the closest real study found the opposite on soft faults — see
   `docs/LITERATURE.md` before treating this as settled or swapping the model. Our own
   benchmark (2026-11-28, `vi_ml/compare_models.py`) has RF ahead of SVM and an MLP here.
5. **Faults are shape-changing by design** (open/short/reversed/ESR/DCR/leak/...).
   Mild value drift is NOT treated as a fault here (a healthy wrong-value part looks
   "good" from shape alone; catching that needs a reference-comparison path — roadmap).
6. **Type prediction is only meaningful when verdict = GOOD.** A shorted/open part
   looks like "short/open", not like its original type. This is expected, not a bug.
7. **14 interpretable features, not 720 raw points.** Interpretable + works with little data.
   12 original + 2 soft-fault features added 2026-11-27 with the owner's OK: `off_slope`
   (blocking-side dI/dV → junction leakage) and `on_res` (conducting-side dV/dI past the knee →
   degraded diode/LED). On 2026-12-02 `off_slope` was redefined: it fits between the two knees,
   found on the voltage axis, with a trimmed line. `knee_V` now needs ≥ 20° of conduction; it is
   the only polarity feature, and a single spike used to flip it. The count stays 14. (A CNN could consume raw points later; separate roadmap item.)

## 7. Known limitations (state these honestly; don't hide them)

- The model is trained on **synthetic data only**. The real check is 53 labelled captures (all
  right): too few to compare with the synthetic numbers, and soft faults only at a few strengths.
  They are also a development set (synth's board model was tuned on them, 52 of 53 on the
  100 pF board, all but one at 1 kHz); a frozen model on a held-out set is planned (`docs/PLAN.md`).
- **Weakest classes** (synthetic, `vi_ml/eval_synth.py`, seeds 1–2): degraded LED 98–98.5 %,
  leaky C 98.2–99.5 %, good LED 97.8–99 % (blue/white LEDs near the drive amplitude), high-ESR C
  99.1–100 %; Zener leak 99–99.5 %; hard faults 100 %.
- **A fault must be visible where the tester measures it.**
  - A C or L whose loss swamps its reactance at the frequency the tester's own ranging picks
    reads as a resistor, and the tester reports a good R with its value. No shape can tell, so
    synth leaves such parts out: 31 % of drawn high-ESR C, mostly big C read at 1 kHz.
  - The labels also leave gaps (C tan δ 8–12 %, L Q 3–8 with 28.5 % of shorted turns, Zener
    leak 1–3× IR max) that the per-fault numbers don't cover.
  - End to end (`hardware/eval_flow.py`), shorted-turn L whose inductance drops to a few mH
    answer OUT_OF_RANGE (17–23 %).
  - A good C of about 10–47 µF is answered wrong 1–2.5 % of the time on synth's board model: the
    1 Hz check at Rr 220 reads its angle 2–6° off and the plan goes back to 1 kHz (`docs/DESIGN.md`,
    2026-12-10 review). Measure a real 10 µF at 1 Hz before changing the ranging.
- **Zener is modelled from the 1N5221B–1N5228B datasheet:** Vz at IZT 20 mA, soft knees as ZZK
  allows, leakage against the IR max table. No real Zener has been captured yet.
  On the softest good knees, `off_slope` still keeps some knee points (0.12 against a true 0.05;
  Codex review, `docs/DESIGN.md`).
- **Board model:** synth's board model is the 1 nF
  board (V/I skew σ 0.5°, noise that falls with the firmware's averaging, ~0.5 % drive and ADC
  harmonics, offsets up to ~0.3 V); the old 50 Hz polling sketch (~2.4° skew) is outside it.
  "Good" C allows DF up to 8 % (our 100 nF ceramics read 4.4–5.1 %); healthy aluminium
  electrolytics can reach DF 10–20 %, which this synth would call high-ESR — ESR limits really
  depend on the capacitor type (needs the reference/type path). "Good" L needs Q ≥ 8, but cheap
  chokes can be Q 2–8 at 1 kHz: untrained, waiting for real inductors (`docs/NEXT_BOARD_SESSION.md` §2).
- **Measuring range:** the model judges |Z|/Rr from 0.25 to 4 with Rr 217.6 Ω … 101 kΩ, so
  resistive parts from ~55 Ω to ~400 kΩ (trained on 100 Ω–300 kΩ); outside that the tester
  answers OUT_OF_RANGE (FAULTY open above 10 MΩ). The Rr jumper is moved by hand when autorange asks.
- **Drive amplitude:** synth trains A = 4.3–5.0 V and the firmware drives ≈ 4.66 V. At ±10 V the
  diode/LED/Zener knees fall outside the training data (`docs/BOM.md` §5). Electrolytic C can't
  be tested yet: the AC drive reverse-biases it (needs a DC bias or a low amplitude).
- Values read −0.65 % at 333 Hz with `case1_frontend_mf` (C5/C6 = 1 nF). The 1 kHz error
  (−0.43 %) was the firmware's trapezoid V/I alignment, and `reader.frontend_to_raw` undoes it
  since 2026-12-02. The 333 Hz cause is open (`docs/research/2026-12-02_adc_error.md`).
- Requires knowing capture settings (A, Rr) for normalization — they travel with the raw data.

## 8. Conventions

- Python 3, standard scientific stack (numpy/scipy/scikit-learn/joblib/matplotlib).
- Determinism matters: keep the RNG seeds; tests rely on reproducibility.
- Thai is fine in comments/docs; keep identifiers and log messages readable.
- When you change `calibrate.py`, `features.py`, `synth.py` or `hardware/reader.py`, **run
  `pytest` before finishing** — those tests guard the invariants (shape, no NaN, C/L direction,
  accuracy floor) and every real-capture verdict.
- Small, surgical changes. Don't refactor the pipeline structure without being asked.
- This project doesn't use Gmail, Google Calendar, or Google Drive. Even if those MCP
  connector tools are available in the session (they're account-level, not project-scoped),
  don't invoke them for anything in this repo.

## 9. What we're working on next (docs/ROADMAP.md is the real list — this is a pointer, not a copy)

`docs/PLAN.md` puts the rest in order (Thai): what "done" means, the owner's decisions, the
parts to order, the model freeze and the held-out test. The next bench session is
`docs/NEXT_BOARD_SESSION.md` (items 2 and 3 below; the board page has `drift` and `samepin`).

1. More real data (Phase B): inductors and Zeners; an electrolytic needs a DC bias or a low
   drive first.
2. A long run of the GPIO32 drift correction (tens of minutes, a power cycle).
3. The 333 Hz value error, then the MCP3208 (arrived 2026-12-02). The bench steps are in
   `docs/research/2026-12-02_adc_error.md`. What the trained model needs from the board, and from
   an MCP3208 (slot correction, more than 18 phases per cycle), is in
   `docs/research/2026-12-10_board_tolerance.md`.
4. UI (not designed yet — will plan later).

## 10. Pointers

- `CONTEXT.md` — glossary for hardware vocabulary (node A/B, Rr, drive amplitude, zero-cal,
  offset reference, burst, auto-range, ...). Read before using these terms loosely in new docs/code.
- `firmware/esp32/README.md` — which sketch does what, which one to flash, and the bring-up
  history behind them.
- `firmware/esp32/dual_board/README.md` — the two-board bring-up: wiring, phase-sync design,
  what's verified vs. still open (the real-circuit sync plan lives here, not in ROADMAP.md).
- `docs/research/` — side investigations (e.g. serial-capture performance) that are
  deliberately *not* roadmap tasks; read before re-investigating the same thing.
- `docs/DESIGN.md` — the reasoning behind every decision above (why 360, why RF, etc.).
- `docs/DATA_CONTRACT.md` — exact input/output formats (raw dict, signature, features, verdict, serial frame).
- `docs/ROADMAP.md` — concrete next tasks.
- `docs/PLAN.md` — the plan to the end of the project; `docs/NEXT_BOARD_SESSION.md` — the next
  bench session step by step (Thai, by node name).
- `docs/RUN_ON_WINDOWS.md` — the board from a fresh clone on Windows, with no tmux and no `tools/`
  (Thai): setup, the zero-cal to copy, `autorange.py` per part, troubleshooting.
- `docs/WORKING_WITH_CLAUDE.md` — how to drive Claude Code effectively on this project.
- `docs/LITERATURE.md` — external literature check on the model-choice and soft-fault
  claims in DESIGN.md, plus how our pipeline's flow compares to closely related published
  work. Read this before changing `train.py`'s classifier stack or `verify.py`'s
  evaluation, or before citing "Selim et al., 2025" as settled. §7 covers the V-I
  loop/Lissajous-feature-engineering choice specifically (separate from the §1-3
  classifier-choice check) — read it before changing `features.py`'s feature set. §8 checks
  the real-data evaluation plan (development set, model freeze, held-out parts, intervals)
  against similar work, and summarises the 2024 V-I curves paper (read; related work only).
