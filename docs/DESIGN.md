# DESIGN.md — Why the system is built this way

This document explains the *reasoning* behind each design decision so that future work
(and Claude Code) doesn't accidentally undo something intentional. If a change conflicts
with a point here, discuss it first.

## The core idea

Each electronic component, when driven by a sine wave through a series resistor, traces a
characteristic **V-I loop** ("signature") on an X-Y plot: a resistor is a line, a
capacitor/inductor is an ellipse, a diode is a bent "hockey stick". A fault distorts the
loop. We turn that loop into numbers and let a model decide good vs faulty. It's analogous
to a doctor reading an ECG: normal shape vs abnormal shape.

## Why an oscilloscope/ADC can measure current at all

A scope/ADC measures **voltage** only. We put a **series "sense" resistor** in the loop:
the same current flows through it and through the component, and by Ohm's law the voltage
across it is proportional to that current (V = I·R). So we read a voltage and treat it as
the current axis. The sense resistor is switchable so we can match components that draw
very different currents.

## Why classification (not regression)

The question is "is it good or faulty?" → a **label**, not a number. Health is binary;
type is 6-class. Predicting the exact component value (e.g. "2.1 kΩ") would be regression
and is explicitly out of scope for now.

The tester does print a value (e.g. "995 Ω", "100.6 nF"), but that is a measurement, not a
prediction: a lock-in of the drive-frequency component gives Z = V/I directly
(`hardware/autorange.lockin_z`). The model never sees or outputs it.

## Why 360 points, indexed by DRIVE PHASE

- **Fixed length**: raw captures vary in length (the Case 1 burst firmware sends 50 points per
  cycle for up to 32 cycles, the older 50 Hz sketches stream 50–65 per cycle, synth draws
  40–60).
  A model can't compare variable-length inputs point-by-point. Resampling to a fixed 360
  makes every signature the same shape → directly comparable, no time-warping needed.
- **Drive phase, not geometric angle**: we index by the phase of the *drive signal* (ωt,
  0–360°), which is monotonic and single-valued. A geometric angle around the loop is
  multi-valued for diodes and straight lines (one angle → several points), which breaks
  the mapping. Drive phase always has exactly one point per degree.
- **Direction preserved**: because points are ordered by phase/time, the loop's traversal
  direction is kept. This is the ONLY still-image cue that separates a capacitor
  (clockwise) from an inductor (counter-clockwise).
- **Why 360 specifically**: an ablation (N = 30, 45, 90, 180, 360, 400, 720) showed
  accuracy is essentially flat — the signal has few harmonics. 360 is generous (1 point /
  degree), clean, and leaves headroom for sharp features. 400 gives no measurable gain;
  smaller (e.g. 180) would also work. Don't "upgrade" to 400 expecting improvement.
- **Coverage**: we capture ≥1 full drive cycle (synth draws 4–32 like `autorange.cycles_for`, the board sends up to 32),
  so all 0–360° are swept; calibration folds the cycles together, bins per degree, averages, and interpolates
  any empty bin. The loop is covered by construction; which quadrants it occupies is part
  of the signature (a resistor is Q1/Q3 only — that's correct, not a gap).

## Why common-factor normalization (never per-axis min-max)

We divide V by the drive amplitude A, and I·Rr by A — i.e. both axes by **fixed
constants**. This keeps signatures dimensionless and comparable **while preserving the
V/I ratio**, so a bigger/smaller loop still means something.

Per-axis min-max (stretch each axis to fill −1..1) would make a 1 kΩ and a 2 kΩ resistor
look identical, erasing exactly the value information we need. So different subplots having
different axis ranges is *correct* — the sizes are part of the signature. Never rescale
axes independently.

## Why these models (staged: simple → smart)

- **RMS-distance baseline (no training)**: measures distance from a known-good reference,
  thresholds it. It's the floor every real model must beat.
- **Random Forest (main)**: accurate with little data, needs almost no tuning, no feature
  scaling required, handles non-linear boundaries, and — crucially — is **explainable**
  via feature importance (we can say *which* features drove a decision). The originally
  cited backing ("Selim et al., 2025", RF beat SVM/KNN on I-V features) could not be
  independently verified — see `docs/LITERATURE.md` §1. The closest verified study on the
  same kind of problem (Dieste-Velasco, 2025, *Integration* 104, 102482) actually found
  ANN (97.9%) and SVM (97.2%) beating RF (93.1%, with a visible train/test overfitting gap)
  on soft-fault classification. RF stays our main model for its explainability and low
  tuning cost — that's a deliberate trade-off we're making, not a literature-settled fact.
  See `docs/LITERATURE.md` §3 before treating RF's superiority as proven. Our own benchmark
  (2026-11-28, `vi_ml/compare_models.py`, 300 training samples per class) agrees with keeping RF
  on our 14 features: RF and gradient boosting 97.3 % on unseen synthetic data, SVM 95.8 %, an
  MLP 95.6 %. More data helped more than another model, so `train.py` now uses 1,200 per class.
- **Isolation Forest (anomaly)**: trained on **good parts only**, flags anything unusual.
  Matches the real world where faulty examples are rare. Lower AUC than the supervised
  model (0.85 on the full-value-range synth, `vi_ml/eval_synth.py`; it was 0.87 on the old
  one-value synth), but needs no faulty data.
- **PyTorch / deep learning (future only)**: 1D-CNN / Siamese / autoencoder are on the
  roadmap for when there's enough *real* data. Not in the current runtime path.

## Why 14 features instead of 720 raw numbers

- Lower dimensionality → learns well from small data, less overfitting.
- Each feature has physical meaning → the model is explainable, and we inject domain
  knowledge (loop area ↔ reactance, knee ↔ diode, rotation ↔ C vs L).
- Raw 720-point input is reserved for a future CNN.

The 14 features (see `features.py`): the original 12 — `signed_area, abs_area, slope0,
phaseVI, aspect, knee_V, symmetry, rms_radius, n_segments, peakV, peakI, spread_ratio` — and
two soft-fault features added 2026-11-27, still physical: `off_slope` (dI/dV on the blocking
side at low current = junction leakage) and `on_res` (dV/dI past the knee on the conducting
side = series resistance). On the full-value-range synth they lifted Zener-leak
recall from ~10% to ~85% and degraded-LED recall from ~20% to ~96%; `slope0` couldn't see
either because its window around 0 V is dominated by the forward knee.

Two definitions were fixed on 2026-12-02 without changing the count. Gemini 4 Neon found the
`off_slope` problems, Codex reviewed the patch, and Claude found the `knee_V` one while checking
the results.
- **`off_slope`.** It used to fit the blocking side where |I| < 10 % of peak, which went wrong
  three ways:
  - that window let in the reverse Zener knee, adding +0.05 to every good Zener;
  - a node-B DC offset moved the plateau in or out of it;
  - cutting on the current axis kept only the low noise excursions of a real leak, so a true
    0.21 read 0.05.

  It now finds both knees from the signature on the voltage axis and fits dI/dV between them
  with a 3-MAD trimmed line. That is offset-invariant and unbiased even for soft knees
  (Zener leak 85.5 → 99.0 %).
- **`knee_V`.** It is the one feature that tells a good diode or LED from a reversed one.
  `phaseVI`, `symmetry` and `slope0` read the same both ways round, because a half-wave pulse
  and its mirror have the same fundamental. It took the first point above 25 % of peak current,
  so a single ADC spike in the non-conducting half flipped its sign. Now it needs ≥ 20° of
  continuous conduction: reversed LED 97.5 → 100 %.

Codex reviewed the `off_slope` patch before it went in: 9 findings, all reproduced.
- **Fixed:**
  - the model-revision guard (above);
  - on a part whose two half-swings are equal (R, C, L), a tiny offset could flip the chosen side
    and jump the slope (−1.38 → −0.13), so near-ties now pick +1;
  - `symmetry` was NaN on an all-zero signature;
  - the patch's own test passed the old knee parameter.
- **Known, left as is** (the model is trained on them, and real Zeners will decide):
  - on the softest good Zeners the knee walk keeps some knee points: off_slope 0.12 against a
    low-bias slope of 0.05;
  - one −100-count spike in a short Zener capture can move it 0.02 → 0.08;
  - on C/L ellipses, where a blocking region means nothing, a single sample changing bins can
    widen the fit window.

## Why faults are shape-changing (and drift is excluded)

Detectable-from-shape faults change the loop: open, short, reversed, high ESR (cap),
leakage (cap), high DCR / shorted turns (inductor), degraded/soft diode, Zener junction leakage
(Zener Vz shift was dropped 2026-11-27: with Vz over a range it is value drift, see below).
A small value drift on an otherwise healthy part does **not** change the shape class — from
shape alone it looks like a healthy component of a different value. Catching parametric
drift needs a **reference-comparison** path (compare against the golden signature for that
exact position), which is a roadmap item, not a flaw in the classifier.

**A fault must show where the tester measures it (2026-12-02).** synth draws a fault's size
against the part's own scale (ESR as a share of X_C, Q for an inductor), but the tester measures
the *faulty* part at the frequency auto-range picks for it, and a fault changes |Z|, so that can
be another frequency. There a 17–814 µF capacitor with 110–207 Ω ESR is measured at 1 kHz, where
X_C is a few ohms: its loop is a good resistor's, and the tester, which isn't told it should be a
capacitor, reports a good R with its value. Every high-ESR C the model missed (23 of 23) and
every high-DCR L (10 of 10) was such a part; shorted turns were mostly measured where their Q
equals a good inductor's. So synth now checks each part at its measuring frequency
(`synth.visible_at`) and redraws it unless a good C has tan δ ≤ 8 %, a faulty one ≥ 12 %, a good
L Q ≥ 8, a faulty one Q ≤ 3, and either stays at least 15° from a resistor's 0°. Catching a
capacitor that reads as a resistor needs the type from the user (the reference path) or a second,
lower frequency; a real one would mostly be an electrolytic, which the board can't drive yet.

*Where* the tester measures is its own ranging flow, not the true |Z| at every frequency
(Gemini review, 2026-12-02). The tester reads 1 kHz, extrapolates with an R + C or R + L model,
checks 1 Hz if the part looks like a short, and re-plans from any reading that lands outside
|Z|/Rr 0.5–2. That flow is one function, `synth.tester_range`: synth uses it with the true Z, and
`hardware/autorange.main` with board readings. Checked there, 31 % of drawn high-ESR C read as a
resistor (they are a few ohms of reactance under the ESR at 1 kHz, and nothing sends the tester
lower), against 12 % when synth ranged with the true Z. The re-plan step was added for big C: at
Rr 1k a ≥ 3 µF part is 1–5 % of the signal, so its 1 kHz angle can be far off and so can the plan
built on it. `hardware/eval_flow.py` runs the flow with noisy readings end to end.

Synth's flow starts at Rr 1k; the board starts wherever the last part left the jumper. Read there,
a reading can be noise (a 193 Ω resistor at Rr 101k read ~500 Ω, the plan stopped at Rr 1k and the
answer was OUT_OF_RANGE: 10 of 120 good R) or hide a Zener (at Rr 10k–100k its current can be
nearly sinusoidal: 69 of 150 good Zeners were ranged as resistors and 67 judged wrong; review of
the real-data path, 2026-12-09). So `autorange.auto_flow` takes a first reading away from Rr 1k
only if it lands in |Z|/Rr 0.5–2 with harmonics ≤ 0.05 (R/C/L read ≤ 0.028 there, Zeners ≥ 0.138),
and otherwise asks for Rr 1k and probes again; any capture on the way that shows a diode/LED/Zener
sends the part to 1 kHz with Rr 1k. With synth's board model every diode, LED and Zener now ends
there from any start (`eval_flow.py`: 1,800 per start, 2026-12-10), and good R/C/L read the same
from any start (`eval_flow.py --start`). The cost is a jumper move when the
last part left the jumper elsewhere and the new one doesn't read clean there. At Rr 1k a good
R/C/L read at |Z|/Rr 30–100 looks nonlinear once in 619, above 100 once in 163 (none of 2,683
below 4; the node B signal is then a few counts). Such a part used to be measured at Rr 1k and
answered OUT_OF_RANGE without being ranged. Since 2026-12-10 (cross-family review) harmonics seen
only in a small current (|Z|/Rr above 4, `RATIO_HI`) must show again in the burst judged at 1 kHz
with Rr 1k, or the part is ranged as an R/C/L from there; harmonics seen with a real current are
believed at once, because a soft Zener knee reads either side of `NONLINEAR_THD` from burst to burst.
With it, good R/C/L read GOOD 99.5–100 % from every start (98.5–100 % before), and the 5,400
diodes, LEDs and Zeners of `eval_flow.py --only nonlinear` (three starts) get the same verdicts,
part for part, as before.

What remains, on synth's board model: a good C of about 10–47 µF is answered wrong 1–2.5 % of the
time (500 runs at 10 µF: 2 FAULTY "short", 1 OUT_OF_RANGE; 200 at 22 µF: 5; at 47 µF: 2). The
1 kHz readings at Rr 1k and 220 are a few % of the signal, so the flow checks 1 Hz at Rr 220,
where |Z|/Rr is 15–70 and the angle reads 2–6° off. `synth.z_model` takes that real part for a
series ESR of hundreds of ohms, which dominates at 1 kHz, so the plan goes back to 1 kHz, where
the cached reading is a few ohms that look resistive and stop the re-plan. 4.7 µF and 100–470 µF
read right. Fixing it touches the ranging synth trains with, or costs jumper moves; measure a real
10 µF at 1 Hz with Rr 220 first (`docs/ROADMAP.md`).

The labels leave gaps on purpose, and what falls in them is out of training and out of
`vi_ml/eval_synth.py`:
- a C with tan δ 8–12 %;
- an L with Q 3–8, which holds 28.5 % of drawn shorted turns;
- a Zener leaking 1–3× its datasheet maximum.

These are borderline by definition, but the per-fault numbers don't cover them.

## Why type is only meaningful when GOOD

A shorted part looks like "short"; an open part looks like "open" — not like the original
component. So the type classifier (trained on good parts) will output a wrong type for a
faulty part. That's expected. The primary, trustworthy output is the good/faulty verdict.

## Why the tester can answer OUT_OF_RANGE (added 2026-11-27)

After normalisation a linear part's loop depends on |Z|/Rr, and synth only trains |Z|/Rr near
1 (auto-range picks 0.5–2). Far outside that, a good part's loop looks like a fault: a good
10 Ω on Rr 221 Ω is an almost vertical line, like a short; a good 1 MΩ on Rr 101 kΩ is almost
flat, like an open. The model called both FAULTY, which is right for the shapes it was trained
on. So `hardware/autorange.judge` checks the lock-in first: no current → FAULTY (open), |Z|
near 0 → FAULTY (short), |Z|/Rr outside 0.25–4 on a linear part → OUT_OF_RANGE with the value
and the Rr or frequency to try instead; everything else gets the model's verdict. A part with
strong harmonics (diode, LED, Zener) skips the short and range checks and gets the model's
verdict. All 53
scored real captures stay with the model (`tests/test_autorange.py`).

## Why the tester can answer REVIEW (added 2026-11-30)

OUT_OF_RANGE is about the measurement: the part is fine to judge, just not at this Rr or
frequency, and re-measuring fixes it. REVIEW is about the part: the measurement is in range,
the model looked, and its p_faulty landed in 0.3–0.7, so the shape sits between good and faulty
(a mild soft fault, or a good part near a fault boundary). Another Rr won't help; a person
checks it, e.g. against a known-good part. `autorange.judge` applies the range rules first
(open, short, OUT_OF_RANGE), then the band, only where the model's verdict would be the answer.

The band was picked on `vi_ml/eval_synth.py`'s 7,200 unseen samples (113 errors):

| band | parts sent to REVIEW | good parts sent | errors inside | accuracy on the rest |
|---|---|---|---|---|
| 0.4–0.6 | 0.8 % | 0.8 % | 20 (18 %) | 98.7 % |
| **0.3–0.7** | **1.9 %** | **1.8 %** | **39 (35 %)** | **99.0 %** |
| 0.2–0.8 | 3.5 % | 3.6 % | 56 (50 %) | 99.2 % |

0.3–0.7 roughly halves the cost of 0.2–0.8 for most of its gain, and leaves all 52 real
captures alone (their p_faulty is below 0.3 or above 0.9). Two-thirds of the errors are
confident, so no sensible band reaches them: 22 of 23 missed high-ESR C have p_faulty < 0.2
(none reaches 0.3), as do 9 of 10 missed high-DCR L and half the missed shorted turns. Those
need features (ESR tilt, knee sharpness), not a band. (2026-12-02: those confident misses turned
out to be parts whose fault doesn't show at the measuring frequency — see "Why faults are
shape-changing". With every label visible and the board model re-measured, the band holds 0.7 %
of parts and 12 of the 30 errors, accuracy 99.7 % on the rest; after the 2026-12-02 review fixes,
0.7 % of parts and 12 of 21 errors, 99.9 % on the rest.) The Isolation Forest flag was tried as a second trigger and dropped:
on parts the model calls GOOD it caught 6 of 91 missed faults (only degraded and reversed
diodes) and flagged 1.8 % of good parts.

## Why synthetic data

No public dataset of V-I signatures exists, and real faulty parts are hard to collect in
quantity. We generate signatures from circuit equations (Ohm's law for R; phasors for C/L;
Shockley for diodes/LED/Zener), for 6 components × good + faulty, with augmentation (noise,
phase jitter, amplitude variation). This lets us build and test the whole system before the
hardware is ready; the plan is to fine-tune / re-validate on real data later.

Since 2026-11-27 synth draws every value over the whole range (R 100 Ω–300 kΩ, C 1 nF–1000 µF,
L 10 mH–10 H), picks the drive frequency and Rr with the same auto-range rule the board uses,
and adds the Case 1 board's measured imperfections (node noise and offset, ADC crosstalk and
spikes, V/I skew, phase-locked sampling). Real captures so far agree with it: the 53 labelled
ones all come out right, and the real good/faulty boundaries of graded soft faults match
synth's ranges (`docs/CASE1_WIRING.md` ADC step 3). The 2026-12-02 audit re-measured the board
model on the 1 nF board (noise that falls as the firmware averages 1000/F ADC pairs per point,
~0.5 % harmonics from the 8-bit DAC and the ADC's nonlinearity, DC offsets as large as the real
captures', A 4.3–5.0 V, skew σ 0.5°), fixed a load-line solver that gave ~15 % of Schottky
signatures amp-sized currents, and set Zener leakage from the 1N5221B–1N5227B datasheet (good:
up to its maximum; leak: ≥ 3× that and ≥ 100 µA at 1 V so this board can see it). The review that
followed rebuilt the Zener from the same datasheet:
- the reverse branch gives 20 mA (IZT) at -Vz and nothing at 0 V. It used to give 1 nA at -Vz,
  which put the 1 mA knee 0.5–0.9 V past Vz, so real 2.4–2.7 V parts were outside the data;
- the knee is as soft as ZZK allows (nVT 0.04–0.25 V);
- "good" and "leak" are set by the total reverse current at 1 V, knee tail plus parallel R,
  against the IR max table.

## Train/serve consistency

The exact same `calibrate` and `features` code path runs during training and during live
inference. If they diverge, the model sees inputs shaped differently from what it learned,
and predictions degrade silently. This is why both `train.py` and `verify.py` call the same
functions — keep it that way.

Same code isn't enough when the code changes and the saved models don't. Since 2026-12-02
`train.py` stores a fingerprint of `calibrate.py` + `features.py` (`features.extractor_id()`, the
syntax tree without comments or docstrings) in `meta.joblib`, and `verify.py` refuses models made
with another one. The Codex review found the failure: with `off_slope` changed and the old models
still on disk, a leaky Zener went from REVIEW (p 0.67) to GOOD (p 0.22) without a warning.
