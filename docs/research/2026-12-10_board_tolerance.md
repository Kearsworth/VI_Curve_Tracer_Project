# What the trained model tolerates from the board, and what the MCP3208 needs (2026-12-10)

**The MCP3208 can replace the ESP32 ADC without retraining, but only under two conditions:**

1. Each channel's samples must be placed at their own conversion times. With the A/B slot left
   uncorrected, health falls to 0.791 and good parts are called GOOD only 44 % of the time.
2. The V–I loop needs more than 18 distinct phases per cycle. At 18 points per cycle, good Zeners
   drop to 0.73–0.80 even with a perfect ADC.

Two ways meet condition 2 with the current models:

- **Drive R, diodes, LEDs and Zeners at 333⅓ Hz with 50 points per cycle.** Health is 0.998. The
  ranging flow changes, so synth would have to follow, and the models would be retrained and frozen
  again.
- **Equivalent-time sampling at 1 kHz** (an offset sample clock, a burst of ~89 cycles). Health
  is 0.995. Only the firmware and the reader change.

On today's board (Case 1), the tightest limits are:

- a fixed V/I skew of +0.5° (node B sampled late);
- DC offsets at 1.5× of what synth trains on;
- noise at 1.5×;
- a drive amplitude above ~4.25 V.

**How these numbers were made.** The `robustness` team job (Gemini 4 Neon XHigh) scored the models
in `vi_ml/models/` unchanged on the 7,200 unseen parts of `vi_ml/eval_synth.py` (seed 1). Most runs
pushed one board parameter past what synth trains on; a few combined them. Its default configuration reproduces
`eval_synth.py` exactly: health 0.997, good→GOOD 0.997, REVIEW 0.71 %.

- A verify pass re-ran all 18 of the job's claims, and all 18 reproduced.
- Claude re-ran these cases, on seeds 1 and 2 where noted, and they matched:
  - nominal;
  - both MCP3208 1 kHz cases;
  - both 333 Hz cases;
  - skew bias ±1° and ±2°.
- Claude added the equivalent-time cases.

Everything here is synthetic: a frozen model on perturbed synthetic boards. The MCP3208 is not
wired.

## 1. Case 1 limits

The job's pass criteria were:

- health ≥ 0.990;
- good→GOOD ≥ 0.990;
- REVIEW ≤ 1.5 %;
- no class below ~0.95.

"synth trains on" is `synth.HW`.

| Board parameter | synth trains on | Keep within | What fails first past it |
|---|---|---|---|
| V/I skew, fixed bias | 0 (σ 0.5° random) | **−1.5° … +0.5°** | +1°: C leak 0.936. +2°: C leak 0.844, D reversed 0.908. −2°: C good 0.973 |
| V/I skew, random σ | 0.5° | σ ≤ 1° | σ 2°: C leak 0.908. σ 4°: R good 0.828 |
| White noise per node | 3–14 counts | ≤ 1.5× | 2×: LED good 0.950. 3×: LED good 0.855, Z good 0.925 |
| Low-frequency noise floor | 1–2.5 counts | ≤ 3× | flat through 3× |
| Drive amplitude A | 4.3–5.0 V (firmware 4.66 V) | **≥ ~4.25 V**, up to 6 V | 4.15 V: LED good 0.920. 4.0 V: LED good 0.825 |
| DC offset per node, after zero-cal | 0.5–5 % of A | ≤ 1.5× | 2×: D reversed 0.939. 4×: D reversed 0.786 |
| ADC INL (and drive harmonics) | 0–4 counts (0–0.6 %) | ≤ 2× | 3×: LED good 0.938. 4×: LED good 0.887 |
| Channel B gain vs A | per-channel cal | ±1 % | +3 %: C leak 0.867 |
| Rr value used to normalise | measured | ±3 % | ±3 % still ≥ 0.995 |

The weak spots follow from the physics:

- **The skew limit is one-sided.** A late node B makes the current look as if it leads more:
  - a leaky C then reads as a healthier one;
  - an early B makes a good C look lossy.
- **Offsets hurt the diodes.** A difference between the two nodes' offsets moves a reversed diode's
  blocking line.
- **A low drive amplitude hides the LED knees.** Blue and white LEDs need most of the drive to turn
  on.

Retraining with the wider skew or offsets lowers the nominal score, because the classes overlap
physically (health 0.997 → 0.993 for skew σ 4°).

## 2. MCP3208 cases

The MCP3208 cases have:

- 12-bit LSB;
- 36 ksps alternating A/B, a slot of 27.8 µs (10° at 1 kHz);
- 18 points per cycle at 1 kHz;
- 50 points per cycle at 333⅓ Hz (33⅓ ksps).

"Corrected" means the trapezoid with the 1/cos(2πfΔt) gain undo, which `reader.frontend_to_raw`
already applies for the ESP32's half-sample alignment.

| Case | Health | good→GOOD | Weakest |
|---|---|---|---|
| ESP32 today (nominal) | 0.997 | 0.996–0.997 | LED degraded 0.980–0.985 |
| 18 pt at 1 kHz, slot **uncorrected** | 0.791 | 0.442 | Z good 0.000, R good 0.070 |
| 18 pt at 1 kHz, corrected | 0.985 | 0.960–0.962 | **Z good 0.790–0.795** |
| the same with a perfect ADC (no noise, ≤ 1 LSB INL, no slot) | 0.984 | – | Z good 0.743 |
| the same, 2.8× more cycles | 0.988 | 0.965 | Z good 0.805 |
| R/D/LED/Z at 333⅓ Hz, 50 pt, corrected (C/L at 1 kHz, 18 pt) | **0.998** | 0.998–0.999 | D reversed 0.984 |
| the same, slot uncorrected | 0.952 | 0.917 | L good 0.605, C leak 0.658 |
| equivalent-time at 1 kHz, corrected, same burst length | 0.988 | 0.983 | LED degraded 0.852 |
| **equivalent-time at 1 kHz, corrected, ~89 cycles** | **0.995** | 0.994 (seeds 1–2) | LED degraded 0.928–0.946, Z good 0.985 |
| retrained on 50/50 nominal + 18 pt corrected (the job) | 0.994 | – | Z good 0.975; nominal 0.996, real 53/53 |

**Why 18 points fail.** It is phase resolution, not noise:

- The perfect-ADC case fails just as badly.
- A longer burst doesn't help.
- `calibrate` draws straight chords between the 18 phases. Across a Zener's knee, the chords add a
  slope where the blocking side should be flat, and `off_slope` (RF importance 0.073) reads it as
  leakage.

The 53 real captures cannot show this. Replayed at 18 points they still score 53/53, because none
of them is a Zener.

**Equivalent-time sampling** sets the drive slightly off an exact multiple of the sample rate.

- In synth's terms, the step is `drift = 1 + 1/(spc · n_cycles)`.
- Each cycle then starts its samples a little later. Over a burst, the sampling phase walks through
  one sample spacing.
- So 18 points × 89 cycles land on 1,602 distinct phases, the same count as today's 50 × 32.
- With the same 32 cycles, each phase bin gets one sample instead of an average. The knees are
  sharp but noisy, and LED degraded falls to 0.85.
- The remaining LED-degraded gap (0.93–0.95 against 0.98) is the other direction of mismatch. The
  knees come out sharper than in the 50-point data synth trains on.

## 3. What the choice involves

The choice of the MCP3208 is the owner's (`docs/PLAN.md` §6, item 3).

- **Any MCP3208 path needs:**
  - the slot handled, by stamping A and B at their own times or by the corrected trapezoid;
  - a new zero-cal and channel gains;
  - a real Zener among its first test parts.
- **333⅓ Hz route:**
  - It gives the best number, and the firmware rate is simple.
  - The tester's flow changes, which means a 1 kHz probe, then a second capture at 333 Hz for
    R/D/LED/Z.
  - `synth.tester_range` must change with it, so the models are retrained and frozen again.
- **Equivalent-time route:**
  - Ranging and synth stay as they are.
  - The firmware must hold the drive/sample frequency offset steadily.
  - The reader must place each sample at its real phase.
- **The held-out test describes one board.** Changing the ADC after the freeze makes the frozen
  model's held-out score describe the old board, so this decision comes before `heldout.py freeze`.

## Reproduce

The scripts are local only (`tools/team/robustness/scratch/`, git-excluded). They expect to sit in
a `scratch/` folder inside a copy of the repository. The job's own scripts are:

- `robustness.py`, which wraps `synth.board_capture` with every parameter exposed;
- `feature_shift.py`;
- `check_flow_and_real.py`;
- `retrain_test.py`.

`claude_interleave_*.py` hold the equivalent-time cases. Each case takes 15–50 s:

```sh
python3 scratch/robustness.py --list
python3 scratch/robustness.py --case nominal,mcp_full_uncorr,mcp_full_trap_comp,mcp_333hz_50pt_trap_comp
python3 scratch/claude_interleave_run2.py      # equivalent-time, seed 1
python3 scratch/claude_interleave_seed2.py     # seed 2
```

The full tables are in `tools/team/robustness/REPORT.md`:

- the sweep of every parameter;
- the feature shifts;
- six retraining runs;
- a falsification check through `autorange.auto_flow` and the real captures.
