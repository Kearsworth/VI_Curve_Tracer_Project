# ROADMAP.md — Next steps (concrete tasks)

Ordered roughly by priority. Check items off as they land.

## Phase A — Hardware/software integration (mostly done: the Case 1 board works end to end)
- [x] ESP32 firmware: generate sine on DAC, read 2 channels on ADC at a fixed, known
      sample rate, stream over USB serial. See `firmware/esp32/README.md`.
      — Stage 3 (`firmware/esp32/loopback/sine_capture`) written and **verified on real
      hardware 2026-09-15**: live capture shows a clean sine in `adc_v_counts`/`adc_i_counts`.
      Caveat: "2 channels" is still code-level only — `adc_i_counts` reads the same physical
      pin as V (no real sense resistor exists yet), so this isn't a true 2-channel capture
      until the real circuit exists. Sample rate is free-running (not a literal fixed-interval
      timer) by design — see `firmware/esp32/README.md` Stage 3 note for why that's still
      "fixed, known" enough.
- [x] Loopback mode: DAC wired to ADC directly (no circuit) to validate the data path
      end-to-end (send waveform, read it back, confirm it matches).
      — Stage 2 (ramp) verified wiring/peripherals. Stage 3 (sine) now verified the same way
      with a real sine drive, timed sampling, and phase-labeled framing — live capture matches
      expected sine shape (peak/trough land near phase ≈ π/2 and 3π/2 as expected).
- [x] `hardware/reader.py`: read serial → counts→volts → build raw dict → hand to
      `calibrate.calibrate()`. Written 2026-09-21, **run against live hardware repeatedly
      since 2026-09-29** (every two-board capture below goes through it). Counts→volts is
      per-channel `ChannelCal`; the default is the ideal formula, which is known to be off on
      this ESP32 (Stage 2), so `--loopback` re-centres each channel on its own sine midpoint.
      That is loopback-only — the real circuit needs a proper offset/gain sweep plus the
      ±10V→0–3.3V return-path gain (still unconfirmed). *Done for Case 1 (2026-11-26/27):*
      `FrontEnd.case1` (each divider's measured gain), zero-cal, and the GPIO32 drift reference.
- [x] Verify a full real capture flows through calibrate→features→verify without changes
      to the ML code. **Done 2026-09-29/30** via the two-board setup below — real captures,
      zero ML-code changes, verdicts came back correctly for all three test shapes.
- [x] **Two-board bring-up** (`firmware/esp32/dual_board/`, written 2026-09-26,
      **verified on real hardware 2026-09-29**): ESP32 #1 (`signature_gen`) fakes a V-I
      signature (line/ellipse/knee, shape selectable live over its own serial port) as a
      stand-in for the real circuit + DUT; ESP32 #2 (`signature_capture`) reads it on two REAL
      non-aliased ADC channels, using a sync-pulse wire to derive phase from a *measured*
      period rather than an assumed frequency — see `dual_board/README.md` for the wiring and
      the phase-sync reasoning. Two physical boards flashed, wired, and run end-to-end through
      `hardware/reader.py` → `calibrate.py` → `features.py`: all three shapes came back
      geometrically correct (`R` correlation +0.9995/aspect 0.014, `C` correlation −0.013/
      aspect 0.981, `D` correlation +0.865/aspect 0.210 — see `dual_board/README.md`'s table).
      `R`'s measured slope (0.59) matched the firmware's hand-coded 0.6 within 2%.
      **Caveat:** sync-derived phase has visible jitter (`n_segments` ~160 vs. an expected
      ~2–4) — shapes are right, fine detail isn't perfectly smooth; likely the un-atomic
      volatile reads already flagged in the README, not yet fixed.
      `hardware/dual_board_signature_check.py` captures all three shapes and plots the
      calibrated V-I loop side by side — rerun this after any firmware change to the pair.
      `hardware/live_pipeline_demo.py` is the live version (both boards read continuously,
      shape switchable with r/c/d keys, shows raw→calibrated→verdict updating in real time) —
      used for the 2026-09-30 professor demo.
- [x] **Dual-core single-board bring-up (updated 2026-10-04, supersedes the external-generator
      sync plan; done in its Case 1 form 2026-11-26/27):** per Dr. Wathis, the drive goes back to the ESP32's own DAC
      (through the confirmed ±10V drive stage), not an external source — so the two-board setup
      and its sync-pulse problem are retired. New plan: one ESP32, two FreeRTOS tasks pinned
      one per core (`xTaskCreatePinnedToCore`) — Core A drives the DAC sine from a LUT (reusing
      `loopback/sine_capture.ino`'s approach), Core B reads both ADC channels and streams CSV,
      same frame format as today (zero `hardware/reader.py` changes). No sync wire needed: both
      cores share one hardware clock, so phase comes from elapsed time since one shared `t0us`,
      exactly like the single-board loopback already does — just parallelized so blocking
      `analogRead()`/`Serial` on the capture side can't jitter the drive timing. See
      `firmware/esp32/README.md` "Dual-core single-board plan" for the full design.
      Step 1 (dual-core loopback, `firmware/esp32/dual_core/dual_core_loopback/`) written and
      **verified on hardware 2026-10-09** (core split works, ~65 samples/cycle, V/I corr
      0.9993 on two real pins — numbers in `firmware/esp32/README.md`). Logic analyzer then found
      UART saturation causing ~1.6 ms sample holes; fixed the same day (bounded line length +
      fixed 333 µs sample grid → 0 dropped samples). Steps 2–4 were done by the Case 1 build
      (next items): the drive stage, the return path (OPA4134 followers + dividers) and real DUTs.
      Every Case 1 sketch keeps this core split (core 0 drive, core 1 ADC). `live_pipeline_demo.py`
      was not ported to Case 1.
      ~~Old plan, retired 2026-10-04: external voltage source/function generator driving the
      DUT directly with a sync pulse into GPIO27 (two options worked out, comparator-IC
      fallback if chatter) — see `dual_board/README.md` Next steps item 3 for the superseded
      detail, kept for the record.~~

- [ ] **Standalone tester plan (drafted 2026-10-10; Stage 0 simulation passed same day, not built yet):** our own
      USB-powered front end — ±5 V drive (MT3608 + ICL7660S rails, NE5532), ESP32-selected Rr
      bank (220 Ω / 1 kΩ / 10 kΩ / 100 kΩ via relays), 50/200/1000 Hz, DMA capture, then ML
      retrained for selectable settings + auto-range. Stages 0–5 and BOM in
      `docs/STANDALONE_TESTER_PLAN.md`. Needs Dr. Wathis's OK since it runs alongside his ±10 V stage.
      **2026-11-25: not being built** — the physical build is Case 1 (his ±10 V stage with
      OPA4134PA + DD1718PA ±15 V, `docs/BOM.md`); this stays as the ±5 V alternative.

- [x] **Case 1 breadboard build** — built and brought up 2026-11-26/27 (`docs/CASE1_WIRING.md`,
      wired by node names, not the generated hole layout). Firmware: `case1_frontend` (50 Hz,
      fallback), `case1_frontend_1k` (1 kHz DMA), `case1_frontend_mf` (1 kHz … 1 Hz by serial
      command, 2026-11-27). Rr 220 Ω / 1k / 10k / 100k by jumper. C5/C6 swapped to 1 nF on
      2026-12-01, new zero-cal; noise unchanged (most of it is below the 18 kHz corner), value error
      at 91–1000 Hz down to ≤ 0.7 % (`docs/CASE1_WIRING.md` ADC step 4). Rr 220 position is
      217.6 Ω by meter (the 221.4 fit belonged to the 100 pF era).
- [ ] **Auto-range on the real board** — `hardware/autorange.py` (also `auto` in the board page)
      measures at 1 kHz, picks frequency + Rr with `synth.auto_range` (the rule synth trains
      with), asks for the Rr jumper move, checks 1 Hz before calling something a short.
      Planning is unit-tested. On hardware: a nonlinear DUT read the same |Z| at all 7
      frequencies, and a 0.1 µF ceramic (2026-11-27) was planned at 1 kHz + Rr 1k by itself →
      100.6 nF, C / GOOD (sweep at Rr 1k: 97–106 nF from 1 kHz to 10 Hz; 3 Hz and 1 Hz unreadable
      at Rr 1k, as expected — `docs/CASE1_WIRING.md` ADC step 3). A 988 Ω resistor: auto → 1 kHz
      + Rr 1k, 995 Ω, R / GOOD; across frequencies it reads within ~0.2 % at ≤ 30 Hz but has a
      repeatable ~1 % / up to 1.1° error at 91–333 Hz (+0.7 % at 1 kHz, where the old 1 kHz
      firmware read +0.08 %) — cause not found yet. A short-circuit sweep shows the channels
      match when they see the same signal (gain −0.13…−0.25 %, timing < 1 µs), so the error only
      appears when the two channels see different voltages; parked — re-check the R sweep after
      the C5/C6 swap. A simulation of the firmware's whole timing chain (`hardware/sim/sim_r_error.py`,
      2026-11-28) gives ~0 at every frequency, so the cause is analog or in the ADC itself, not in
      the timing or averaging. Next-session checklist: `docs/NEXT_BOARD_SESSION.md`.
      **2026-12-01, C5/C6 = 1 nF:** the common error term shrank 3–5× at every frequency, so the
      main cause sat at the ADC input; R 988 now reads −0.43 / −0.70 / −0.16 % at 1000 / 333 /
      91 Hz (100 pF the same day: +1.52 / +0.96 / −1.32 %), the rest unexplained. The short sweep's
      "gain −0.25…−0.29 %" is the jumper's own ~3 Ω, not a channel mismatch. Kit check with `auto`
      (100 Ω, 1k, 10k, 100k, 0.1 µF): all GOOD within ±1.5 %.
      **Bug found 2026-12-01:** `auto` started at Rr 1k with a 100 kΩ resistor saw harmonics
      0.21–0.24 (the current is in the noise at |Z|/Rr ≈ 95), called it nonlinear, kept Rr 1k and
      answered FAULTY (nonlinear). Fixed the same day: `autorange.is_nonlinear` also needs the
      harmonics at 3× what the noise alone gives (noise reads 1.4–1.9×, real diodes/LEDs 41×+),
      used by both the plan step and `judge` (tests in `tests/test_autorange.py`).
      Then 1 nF (Rr 100k, needs a jumper move) and a big electrolytic (needs low amplitude —
      not supported yet).
      **Review of the real-data path (2026-12-09; an agy Gemini job, every claim re-run by Claude,
      `tools/team/hwpath-review/`).** Fixed the same day, with tests:
      - `auto` probed where the jumper was left and planned from that reading. At Rr 10k–100k a
        Zener can look linear (69 of 150 good Zeners on synth's board model were ranged as
        resistors), and a small R read at Rr 101k is noise (10 of 120 good R ended OUT_OF_RANGE).
        `autorange.auto_flow` now probes again at Rr 1k unless the reading is in |Z|/Rr 0.5–2 with
        harmonics ≤ 0.05, and a nonlinear capture on the way goes to 1 kHz / Rr 1k
        (`docs/DESIGN.md`). `eval_flow.py` runs `auto_flow` itself (`--start` picks the jumper),
        and since 2026-12-10 also diodes, LEDs and Zeners drawn as synth trains them: from every
        start all end at 1 kHz with Rr 1k, right 95.5–100 % per class, at most 1 % wrong.
      - `judge`: an open at Rr 101k could read SNR 8–15 from crosstalk and the socket's pF and was
        answered OUT_OF_RANGE (14 of 300 synth opens); |Z| > 10 MΩ is now FAULTY (open).
      - `lockin_z` fits [1, cos, sin]: with lost serial rows the plain mean read a 0.1 µF 1 % low.
      - `capture` takes a burst again when its trailer reports ovf / resyncs / timeouts (all 113
        saved bursts read 0).
      - `collect.py`: commands acknowledged (`autorange.capture`); the zero-cal labels.csv names
        is found beside the captures or copied in; ESR/leak limits from synth's constants (no
        existing label changes).
      - `reader.py`: bursts at two drive frequencies in one capture are refused; a GPIO32 reading
        more than 150 counts from the zero's is refused (a floating pin would shift both nodes by
        volts); `--port` keeps the burst's reference reading.
      - Docs: A range 4.3–5.0 V, the `off_slope` definition, Rr 217.6 Ω; the real-capture test
        checks A against synth's range.

      Not changed: `trapezoid_gain` for the 1k firmware's `vi_align=interp` (−0.4 % in theory, but
      its own 988 Ω capture reads right without it). **Open, the owner's call:** `reader` keeps
      the whole cycles between the first and the last phase wrap, so a 32-cycle burst keeps 30 and
      a 1 Hz burst (4 cycles) keeps 2; changing it touches every capture and synth's board model.
      *Measured 2026-12-10* on the 52 real captures with a zero-cal: using every sample instead
      moves |Z| by a median 0.06 % (at most 0.22 % on a real part; only the open and short
      captures, whose |Z| is noise, move more) and p_faulty by at most 0.058, and flips no verdict.
      Claude's advice: leave it.
      **Cross-family review of the 2026-12-09/10 work (2026-12-10; an agy Gemini job,
      `tools/team/diff-review/`, all 11 repros re-run by Claude).** Fixed the same day, with tests:
      - The Rr position: nothing in a capture shows it (Rr cancels out of I·Rr/A), and a capture
        that failed after a jumper move left the old position recorded, so the next part read a
        100 kΩ resistor as 1 kΩ, GOOD, with no error. Every move is now recorded at once in
        `tools/board_settings.json` (`autorange.save_rr`; `auto`, `heldout.py`, `collect.py`), the
        board page reads it before each command, and `heldout.py collect` asks where the jumper is
        before the first part (`--rr` skips the question).
      - CI: `test_main_on_a_faked_board` needed trained models, which a fresh checkout lacks.
      - `same_pin.py` uses amplitudes, as the research note says: the phase labels' origin moves
        ±1° from burst to burst (65 captures of 2026-11-27), and phasors read up to ~0.1 % high.
        Each P1 run counts as its mean (before, 8 of 10 P1 bursts had no weight), and the ± has
        the P1 runs' error in it.
      - `eval_real.py` refuses the held-out folder (it would use `vi_ml/models`, count repeats and
        skip `judge`); `heldout.py`'s report lists every capture instead.
      - `reader.parse_capture`: rows from before any header must match the next burst's frequency.
      - `capture` raises after three bursts that dropped samples (it kept the third), and
        `drift_run.py` skips such bursts and never waits for Enter on a USB hiccup.
      - `auto_flow`: harmonics seen only in a small current (|Z|/Rr above 4) must show again in the
        burst judged at 1 kHz / Rr 1k, or the part is ranged as an R/C/L from there (replayed from
        Rr 100k, a 38 kΩ resistor had been answered OUT_OF_RANGE without ranging). The review's own
        fix (judge the far probe's burst) made that resistor FAULTY in a replay, so it wasn't taken.
        `eval_flow.py` from the three starts: good R/C/L 99.5–100 % (98.5–100 % before); the 5,400
        diodes, LEDs and Zeners of `--only nonlinear` get the same verdicts, part for part.
      - `heldout.py freeze` also hashes `hardware/eval_real.py` (score rebuilds the raw data with
        it) and the firmware sketch.
      - The drive-frequency strata in `docs/PLAN.md` §8 / `docs/LITERATURE.md` §8 had edges from a
        12 % grid and missed L 3.18–7.96 H; now from bisection.
      - `drift_run.py` passes only if every burst is answered GOOD by `judge` (an all-FAULTY run
        passed); stale test counts in `README.md` / `docs/PLAN.md`.
      - Found while checking the fixes: `read_burst` looks again for waiting bytes just before it
        resends a command. A PC held up between reading and deciding sent the command twice while
        the answer was arriving (once, in a clean-checkout run beside three evaluations; a test now
        holds the PC up), and the board then settles again (up to 2 s at 1 Hz).
      - Also found: `rr 10k` typed on the board page, or `auto --rr 10000`, was used as 10000 Ω, not
        the 10k position's 10290 Ω, so every value read 2.9 % low (2.2 % at 1k), past the ±1.5 % the
        tester claims. `autorange.snap_rr` takes a value within 5 % of a position as that
        position's measured value (`auto`, `heldout.py`, the board page). The model's inputs don't
        depend on the Rr assumed (I·Rr/A = V_B/A, |Z|/Rr = V/V_B); the value read, the plan and the
        10 MΩ open limit do.

      **Open:** a good C of about 10–47 µF is answered wrong 1–2.5 % of the time on synth's board
      model (10 µF, 500 runs from Rr 1k: 2 FAULTY "short", 1 OUT_OF_RANGE). The 1 Hz check at
      Rr 220 (|Z|/Rr 15–70) reads the angle 2–6° off; `synth.z_model` takes the real part for an
      ESR of hundreds of ohms and plans 1 kHz, where the cached reading looks resistive and stops
      the re-plan (`docs/DESIGN.md`). A fix touches `synth.tester_range` (retrain) or adds jumper
      moves. First capture a real 10 µF film C at 1 Hz with Rr 220 and read its angle.
- [x] **Offset drift → automatic zero (found and built 2026-11-27):** node offsets moved by up to
      ~0.25 V within minutes, the same way on both channels (likely the ESP32 3V3 feeding the
      dividers; the ADC isn't ratiometric). A third divider with its input at GND now sits on
      GPIO32; `case1_frontend_mf` reads it after every burst (`ref_counts=` on the `# burst=`
      line) and `reader.py` subtracts its move since the zero capture from both channels. Over a
      2-minute check the corrected baseline stayed within ~25 mV where the uncorrected one moved
      26–62 mV. Still to see: a long run (tens of minutes, a power cycle). The zero must be taken
      with this firmware (`docs/CASE1_WIRING.md` ADC step 3).
- [ ] **ADC decision experiment:** flash `firmware/esp32/loopback/adc_step`, run
      `python3 hardware/adc_check.py --port <port>` with a multimeter on GPIO34. Budget ≈ 2
      counts (10 mV at the ±10 V return-path scale). PASS → internal ADC; BORDERLINE → also
      order the external ADC; FAIL → external ADC (AD7606-class: simultaneous, ±10 V input).
      Write ADR-0001 once chosen. Budget ceiling was $30 (external module may need ~$40);
      2–3 weeks lead time.
      *Status 2026-11-28:* this step test and ADR-0001 were never done. Case 1 runs on the
      internal ADC (DMA, the eFuse calibration table, zero-cal, GPIO32 offset reference) and reads
      24 kit resistors within ±1.5 % of a multimeter, so nothing has needed the external ADC yet.
- [x] Drive at ~1 kHz for real C/L captures (synthetic data was tuned to 1 kHz then: 100 nF and
      100 mH look open/short at 50 Hz). Done with DMA on the internal ADC: `case1_frontend_1k`
      (2026-11-27), then `case1_frontend_mf` (1 kHz … 1 Hz). Real C captured; no real L yet
      (Phase B).
- [x] Measured `A`: `reader.frontend_to_raw` takes A from node A itself (half its 1st–99th
      percentile span). Amplitude leveling wasn't built: it is only needed if A leaves synth's
      4.3–5.0 V band (4–6 V until 2026-12-02), and the board sits at ≈ 4.66 V.
- [x] Current from two matched channels, in the Case 1 form: the DUT sits between node A and
      node B with Rr from node B to GND, so V_DUT = V_A − V_B and I = V_B / Rr
      (`reader.FrontEnd.dut`), each channel with its own measured divider gain
      (`FrontEnd.case1`). A short-circuit sweep shows the two channels agree within 0.25 % and
      1 µs (`docs/CASE1_WIRING.md` ADC step 3).

## Phase B — Real data & validation (current focus)
- [ ] **Retrain `synth.py` at A = 10 V — only if the drive is raised to ±10 V** (added
      2026-11-25). `calibrate.py` divides V by A, so a ~0.6 V diode knee lands at 0.6/5 = 0.12
      in training but 0.6/10 = 0.06 at ±10 V: a different normalised shape, i.e.
      out-of-distribution. R, C, L scale with A and are unaffected. `synth.py` draws A from
      4.3–5.0 V for every component (4–6 V from 2026-11-27 to 12-02), and the Case 1 firmware drives
      A ≈ 4.66 V, so D/LED verdicts today are in distribution. If the amplitude goes up, add
      A = 10 to the training set, then rerun `pytest` (the accuracy-floor test retrains the
      models). Reasoning: `docs/BOM.md` §5.
- [ ] Capture real signatures for R/C/L/D/LED/Z on the Case 1 board, good and (deliberately
      created) faulty. *Started 2026-11-27:* `hardware/captures/`
      (labels.csv) has R, C, diode, LED good; open, short, reversed diode, reversed LED; and soft
      faults built from good parts (leaky C, high-ESR C, degraded diode). Since 2026-11-27 also
      24 good resistors 100 Ω – 300 kΩ from a 1 % kit (`hardware/collect.py r`): all GOOD, values
      within ±1.5 % of a multimeter. Graded soft faults from kit resistors (`esr`, `leak`,
      `degraded`, `led`, 16 parts): every scored one right, and the model's real-data boundaries
      match synth's ranges (`docs/CASE1_WIRING.md` ADC step 3). Outside the trained range
      (`r_oor`: 10 Ω, 47 Ω, 470k, 1M) the values are still right but the model calls the
      extremes FAULTY (short-/open-like shapes). Done: `autorange.judge` answers OUT_OF_RANGE with the
      value when |Z|/Rr is outside 0.25–4, open/short from the current and |Z|, and the model's
      verdict everywhere else (all 52 scored captures stay with the model). Still missing L,
      Zener and an electrolytic C.
- [ ] Re-run evaluation on real held-out data; compare to the synthetic numbers.
      *First pass 2026-11-27:* `python3 hardware/eval_real.py` → 52/52 verdicts correct (still
      too few to compare with the ~98 % synthetic number; soft faults are strong versions only).
      *2026-12-09:* the 53 scored captures are a **development set**, not a held-out one: synth's
      board model was tuned on them (offsets from 38 R/C captures, harmonics from real C/R) and
      features were changed while looking at them. 53/53 gives a 95 % Wilson interval of 93–100 %
      (good 33/33 90–100 %, faulty 20/20 84–100 %; `eval_real.py` prints it), and 52 of the 53 were
      taken with C5/C6 = 100 pF, all but one at 1 kHz. Plan (`docs/PLAN.md` §8): freeze the model
      (git tag, `features.extractor_id()`, model hashes, `requirements-lock.txt`), write the
      held-out plan with labels before measuring (~120 parts, ≥ 20 per type, ≥ 40 faulty), capture
      it through the tester's own flow (`auto`) into `hardware/captures/heldout/`, and report the
      confusion matrix with intervals (`hardware/heldout.py score`). Nothing is tuned on that set.
      *2026-12-10:* the tool is `hardware/heldout.py` (`freeze` / `check` / `status` / `collect` /
      `score`, tests in `tests/test_heldout.py`). `freeze` copies the models out of `vi_ml/models/`,
      which every `pytest` run retrains, and hashes the code that makes the answer. `collect` runs
      the board's `auto` code and shows only the measured value, never the verdict. `score` uses the
      frozen models and writes `report.md` with the tables of `docs/PLAN.md` §8.
- [ ] Fine-tune / retrain on a mix of synthetic + real; keep the synthetic pipeline as
      a bootstrap.

## Phase C — Model quality (soft faults)
- [x] Quick experiment first: benchmark ANN and SVM against the current RF on the
      *existing* 14 features, focused on the weakest soft faults. Motivated by
      docs/LITERATURE.md §3 — a closely related published study found ANN/SVM beating RF
      specifically on soft faults. **Done 2026-11-28** (`python3 vi_ml/compare_models.py`: each
      model tuned by 5-fold CV on train.py's split with its former 300 samples per class, scored
      on 7,200 unseen synthetic samples and the real captures):

      | model | unseen acc | good → GOOD | Zener leak | shorted turns | high-ESR C | leaky C | real |
      |---|---|---|---|---|---|---|---|
      | RF (train.py; CV picks the same settings) | 97.3 % | 98.7 % | 81 % | 83 % | 84 % | 87 % | 52/52 |
      | gradient boosting | 97.3 % | 97.9 % | 83 % | 86 % | 86 % | 88 % | 52/52 |
      | SVM (RBF) | 95.8 % | 98.1 % | 68 % | 76 % | 81 % | 81 % | 51/52 |
      | MLP (128, 64) | 95.6 % | 98.0 % | 44 % | 80 % | 82 % | 84 % | 51/52 |

      The published ranking doesn't carry over to these features, so RF stays. Gradient boosting
      ties overall but calls more good parts FAULTY and gives near-0/1 probabilities on the real
      boundary parts. More data helps more than another model: RF trained on 14,400 samples →
      97.9 %, Zener leak 89 %, leaky C 93 %, good parts and real captures unchanged; shorted turns
      (~83 %) and high-ESR C (~87 %) don't move, so they need features (below).
- [x] Train on more synthetic data. **Done 2026-11-28:** `train.py` 300 → 1,200 samples per
      component and health (14,400 in all). `vi_ml/eval_synth.py`: health 97.3 → 97.8 %, MCC
      0.941 → 0.951, good parts GOOD 98.7 → 98.8 %, Zener leak 81 → 86 %, shorted turns 83 → 87 %,
      high-ESR C 84 → 85 %, leaky C 87 → 90 %; real captures still 52/52; `train.py`'s own test
      split 97.4 → 98.4 %. Costs: `train.py` ~40 s, `eval_synth.py` ~1 min, `pytest` ~1.5 min
      (was ~25 s; `tests/test_pipeline.py` retrains twice).
- [x] **synth's board model matched to the DMA firmware** (2026-11-28): crosstalk 0–3 % → 0–0.5 %
      (measured 0.07–0.2 %), V/I skew σ 1.5° → 0.75° (measured < 1 µs on a short, 0.3–0.6° on a
      resistor at 1 kHz, 1.1° worst at 333 Hz). The old values came from the polling firmware and
      blurred the ~3.4° that separates a good C (DF ≤ 6 %) from a high-ESR one (≥ 12 %).
      `vi_ml/eval_synth.py`: health 97.8 → 98.4 %, MCC 0.951 → 0.965, good parts GOOD 98.8 → 99.1 %,
      high-ESR C 85 → 90 %, leaky C 90 → 97 %, shorted turns 87 → 91 %, Zener leak 86 → 89 %; real
      captures still 52/52. Trained on the cleaner board, the model calls more good parts FAULTY if
      the board gets worse (on data made with the old settings: good parts GOOD 96.5 %), so redo
      this check after hardware changes.
- [x] Report MCC, a confusion matrix and the RF's train-vs-test gap, as the soft-fault
      literature does (docs/LITERATURE.md §3, §7). *Done 2026-11-28:* `vi_ml/eval_synth.py`
      prints MCC (0.97), the health confusion matrix and recall per fault on 7,200 unseen
      synthetic samples; `vi_ml/compare_models.py` prints train / CV / unseen accuracy (RF at
      300 per class: 99.5 / 97.3 / 97.3 %, a 2-point train gap as the literature warns, but no
      loss on unseen data).
- [x] Add features targeting soft faults: reverse-leakage slope, ESR tilt / loss tangent,
      diode knee sharpness. *Partly done 2026-11-27:* `off_slope` (reverse leakage) and
      `on_res` (forward series R) in `features.py`. *2026-12-02:* ESR tilt isn't needed — the
      missed high-ESR C read as pure resistors where they were measured (synth audit below), and a
      loss tangent is only a monotonic transform of `phaseVI`, which a Random Forest gains nothing
      from. **Done 2026-12-02** with two fixes to existing features (still 14):
      - `off_slope` redefined (found and built by Gemini 4 Neon, reviewed by Codex, integrated
        by Claude). The old window let in the reverse Zener knee (+0.05 on every good Zener),
        moved with node-B DC offset, and cut on the current axis, which flattened real leaks
        (true 0.21 read 0.05). It now fits dI/dV between the two knees, found from the signature
        on the voltage axis, with a 3-MAD trimmed line. Zener leak 85.5 → 99.0 % on the datasheet
        Zener model below (92.0 → 99.5 % on the old one), good Zener 98.5 → 99.0 %.
      - `knee_V` needs ≥ 20° of continuous conduction. It is the only feature that tells a good
        LED from a reversed one, and one ADC spike in the wrong half used to flip its sign:
        reversed LED 97.4–97.5 → 99.5–100 % on two unseen seeds.
      - Codex reviewed the `off_slope` patch: 9 findings, 9 reproduced in a sandbox.
        - Fixed: models trained with another `calibrate`/`features` are now refused
          (`features.extractor_id()` in `meta.joblib`); the near-tie side flip on R/C/L; NaN
          `symmetry` on an empty signature; the test's knee argument.
        - Left as known risks until real Zeners are captured: a soft-knee bias (0.12 against
          0.05), spike sensitivity on short Zener captures, and window jumps on C/L ellipses.
          Details are in `docs/DESIGN.md` "Why 14 features".
- [x] Add a confidence "review band" (e.g. predict_proba in 0.4–0.6 ⇒ flag for human
      review) to catch the low-confidence misses. **Done 2026-11-30:** `autorange.judge`
      answers REVIEW when p_faulty is in `verify.REVIEW_BAND` = 0.3–0.7, after the range rules
      (open, short, OUT_OF_RANGE). On `vi_ml/eval_synth.py`'s unseen set it sends 1.9 % of parts
      (1.8 % of good ones) to REVIEW and holds 39 of the 113 errors; accuracy on the rest
      98.4 → 99.0 %. Zener leak gets the most (21 % of them go to REVIEW). 0.4–0.6 held only 18 %
      of the errors. Real captures: none in the band, still 52/52. The other two-thirds of the
      errors are confident (missed high-ESR C all below 0.3), so the feature item above still
      matters. Comparison and reasoning: `docs/DESIGN.md` "Why the tester can answer REVIEW".
- [x] **Audit synth against the board and the physics. Done 2026-12-02** (owner: "synth was
      built for the demo; fix it properly"). Found by looking at what each missed part looks like
      where the tester measures it:
      - *Labels that no shape can show:* a fault was sized at the frequency of the good part, but
        auto-range measures the faulty part elsewhere. All 23 missed high-ESR C (17–814 µF, ESR
        110–207 Ω at 1 kHz) and all 10 missed high-DCR L read as pure resistors there; 14 of 18
        missed shorted turns had Q 6.6–9, like a good L. Now `synth.visible_at` redraws a part
        unless its label shows at its measuring frequency (good C tan δ ≤ 8 %, faulty ≥ 12 %; good L
        Q ≥ 8, faulty ≤ 3; at least 15° from a resistor). Leaky C started at tan δ 8 %, against a
        6 % good ceiling; now 12 %.
      - *A bug:* the load-line Newton solver didn't converge for Schottky diodes with n ≈ 1 (up to
        6 A from a ~5 mA circuit, ~15 % of Schottky signatures); now bisection.
      - *Zener leak vs the datasheet:* 1N5221B–1N5227B allow 100 µA (2.4 V) … 15 µA (3.6 V) at
        1 V, so the old "leak" of 10–20 kΩ was in spec. Good Zeners now leak up to that maximum;
        faulty ones ≥ 3× it and ≥ 100 µA at 1 V (weaker leaks sit under the noise).
      - *Board model, re-measured:* noise per point falls with the firmware's averaging
        (sweep 2026-12-01: 9 → 1.7 counts from 1 kHz to 1 Hz ≈ √(9²/M + 1.7²); synth had 3–14 at
        every frequency); cycles per capture as `autorange.cycles_for`; jitter in µs; V/I skew σ
        0.75° → 0.5° (≤ 0.23° on R 988 at 1 Hz–1 kHz with 1 nF); A 4–6 → 4.3–5.0 V (board
        4.62–4.66); labels' phase offset ±5° → ±1° (`reader.py` aligns them); drive harmonics
        (8-bit DAC) and ADC nonlinearity, ~0.5 % per harmonic like the real C and R (synth had
        none); DC offsets as wide as the real captures (node A |DC| up to 314 mV, synth had σ 28 mV).
        The last two were why the real 100 nF capture `2026-11-27_mf1k_C100n_auto` reached p_faulty
        0.39 mid-audit: its 0.2 V offset put `on_res` outside anything synth made.
      - *Result* (`vi_ml/eval_synth.py`; the test set's labels changed too, so this is not only a
        better model): health 98.4 → 99.6 %, MCC 0.965 → 0.991, good parts GOOD 99.1 → 99.8 %,
        anomaly ROC-AUC 0.83 → 0.85; high-ESR C 90 → 99.5 %, leaky C 97 → 99.5 %, high-DCR L
        95 → 100 %, shorted turns 91 → 100 %, degraded diode 97 → 100 %, Zener leak 89 → 92 %;
        REVIEW holds 0.7 % of parts. Real captures 52/52, none in the review band (closest:
        C100n_auto 0.14, LED + 220 Ω 0.87). Fed a worse board (skew 1°, noise 3–14 counts at every
        frequency, A 4–6 V), good parts stay GOOD 99.1–99.4 %. `tests/test_synth.py` holds the
        solver, label, cycle, noise and amplitude checks.
      - *Left open:* "good" L stays Q ≥ 8 although cheap chokes are Q 2–8 at 1 kHz (decide with
        real inductors); Zener leak (feature item above, since done).
- [x] **Cross-model review of the audit. Done 2026-12-02.** Gemini 4 Carbon reviewed the
      uncommitted audit: 12 findings, 10 confirmed by re-running. Fixed:
      - *Oracle ranging:* synth picked F and Rr from the true Z at every frequency; the tester
        reads 1 kHz and extrapolates. The ranging flow now lives once in `synth.tester_range`
        and `hardware/autorange.main` runs the same function on the board:
        1. 1 kHz probe;
        2. `z_model` → `auto_range`;
        3. a 1 Hz check if it looks like a short;
        4. new: re-plan up to twice from a reading that landed outside |Z|/Rr 0.5–2.

        Labels are now checked at the tester's own F. Of drawn high-ESR C, 31 % read as a
        resistor there (12 % under the oracle) and are left out.
      - *Re-plan, measured:* through the flow with noisy readings (`hardware/eval_flow.py`),
        good C were GOOD 411/500 before the re-plan step (the reviewer's simulation, reproduced),
        because a ≥ 3 µF C read at Rr 1k is 1–5 % of the signal. Same harness, 200 parts per class, without → with the re-plan step:
        - good C GOOD 90.5 → 99.5 % (6.5 % → 0 mis-ranged);
        - high-ESR C right 94.9 → 99.3 %;
        - leaky C OUT_OF_RANGE 4.8 → 0 %.

        Shorted-turn L whose inductance fell to a few mH stay OUT_OF_RANGE (17–23 %): below what
        Rr 220 can judge at 1 kHz.
      - *Zener model:* the reverse branch gave 1 nA at -Vz, so 1 mA sat 0.54–0.89 V past Vz and
        real 2.4–2.7 V Zeners fell outside the training data. Now:
        - |I| = 20 mA at -Vz (IZT of 1N5221B–1N5236B) and I(0) = 0;
        - knee softness nVT 0.04–0.25 V (datasheet ZZK says real low-voltage knees are soft);
        - IR max at 1 V from the datasheet table (the old formula was 17–23 % low at 2.7–3.0 V);
        - the leak label set by the total reverse current at 1 V (knee tail plus parallel R):
          good ≤ IR max, leak ≥ 3× and ≥ 100 µA.
      - *Serial (`read_burst`):* every line of a command must be answered (a dropped `f` line
        used to pass); a `# error` about junk flushed by the leading newline no longer aborts;
        no resend while an answer is arriving; NUL junk glued to an answer is handled;
        `capture` allows for a slow burst still running; `reopen` retries the port after the Rr
        move.
      - *Smaller:* ADC INL no longer adds a DC offset (zero at code 0); `visible_at` rejects
        impossible Z; noise test now checks the middle frequency and a floor; stale numbers in
        the docs.
      - *Refuted:* "reopening the port can reset the ESP32 via RTS" (on this board it doesn't,
        tested 2026-12-02).
      - *Not a fix, stated instead:* 28.5 % of shorted-turn draws sit in the Q 3–8 band between
        the good and faulty labels and are left out of training and of `eval_synth.py`, as are
        Zener leaks between 1× and 3× IR max.
      - *Result* (`vi_ml/eval_synth.py`, seed 1; seed 2 alike): health 99.7 %, MCC 0.993, good
        parts GOOD 99.7 %, type 100 %, anomaly ROC-AUC 0.85. REVIEW holds 0.7 % of parts and
        12 of the 21 errors (99.9 % right on the rest). Weakest: leaky C 98.2 %, degraded LED
        98.0 %, good LED 99.0 %, high-ESR C 99.1 %. Real captures 52/52, none in the band (53/53
        with the 1 nF + 47 kΩ capture from the 2026-12-03 board check of the new `auto`).
      - *Board check of the new `auto`, 2026-12-03:*
        - R 988 Ω started at Rr 100k: asked for the 1k jumper, then GOOD at 991.7 Ω;
        - C 100 nF: GOOD, 100 nF;
        - C 1 nF: GOOD, 1.07 nF at Rr 100k;
        - 1 nF + 150 Ω: GOOD, correctly, since ESR/X_C is 0.001;
        - 1 nF + 47 kΩ: FAULTY (p 0.998, now a labelled capture).

        No timeouts across the jumper moves. Not exercised on the board: the re-plan step and
        the 1 Hz check, which need a µF part.
        pytest 263.
- [x] **1 kHz value error. Done 2026-12-02** (Codex analysis, verified by re-running it). The
      firmware aligns V and I by reading node A as the mean of the A conversions 10 µs either side
      of B. That scales A's fundamental by cos(2πf·10 µs) and makes |Z| read
      (1 + Rr/R)(cos − 1) low: −0.401 % predicted against −0.431 % measured on the 988 Ω resistor
      at 1 kHz. `reader.frontend_to_raw` now undoes it from the header (`vi_align=trapezoid`,
      `adc_us_per_conv`), and the resistor reads 987.7 Ω. At 333 Hz it explains only −0.045 % of
      −0.70 %. The rest (6.4 Ω) is still open, moderately likely in the ADC input path. Bench
      steps that separate it, and the MCP3208 plan, are in `docs/research/2026-12-02_adc_error.md`.
- [ ] **333 Hz residual, then the MCP3208** (MCP3208-CI/P arrived 2026-12-02). Order in
      `docs/research/2026-12-02_adc_error.md` §4:
      1. With the stock firmware, feed GPIO34 and GPIO35 from the same divider output (P1, then
         P2) and compare the 333 Hz reading. Recovery points at switching between unequal
         inputs; no change points at static transfer or an upstream error. *Ready 2026-12-09:*
         board page `samepin P1` / `samepin P2`, analysis `hardware/same_pin.py`, steps in
         `docs/NEXT_BOARD_SESSION.md` §2.
      2. Then wire the MCP3208:
         - VDD and VREF at 3.3 V, so SPI goes straight to the ESP32: CLK GPIO18, DIN GPIO23,
           DOUT GPIO19, CS GPIO27;
         - CH0/CH1/CH2 from P1/P2/P_ref.

         Its ~36 ksps at 3.3 V allows 50 points per cycle up to ~360 Hz, or 18 at 1 kHz. A/B are
         one conversion slot apart and need aperture-aware fitting.
         *2026-12-10, what the trained model needs from it* (`docs/research/2026-12-10_board_tolerance.md`,
         synthetic, team job `robustness`, reproduced):
         - The slot must be corrected. Uncorrected, health falls to 0.791.
         - 18 points per cycle at 1 kHz lose good Zeners (0.79), even with a perfect ADC.
         - Either fix keeps today's models: R/D/LED/Z at 333⅓ Hz with 50 points (0.998, but the
           ranging changes, so retrain and freeze again), or equivalent-time sampling at 1 kHz
           (0.995; firmware and reader only).
         - Decide before the held-out freeze.
- [ ] Consider a reference-comparison (RMS-distance) path to catch parametric value drift
      that the shape-only classifier can't.
- [ ] (Later) Electrolytic / polarized capacitors: a ±5 V AC drive reverse-biases them, so
      hardware tests use film and ceramic caps only for now. Supporting electrolytics needs a
      DC bias on the drive — a drive-stage change.
- [ ] Zener is deferred: keep it in `synth.py`/`train.py`, leave it out of hardware validation,
      and report accuracy on R, C, L, D, LED.
- [ ] (Later) Multi-frequency capture (e.g. 100 Hz / 1 k / 10 k) stacked, to separate soft
      C/L faults.

## Phase D — Product
- [ ] UI (not designed yet — plan first: likely a simple desktop or web app that shows the
      live signature + verdict). Reuse `verify.verify(raw)` as the backend call.
- [ ] Package as a single device flow (ESP32 does drive + capture; PC or phone shows result).
- [ ] (Later, owner's idea 2026-11-27) Rr chosen without a hand-moved jumper: relays, or a
      potentiometer whose actual value an ESP32 pin senses.
- [ ] (Later) A wider range: Rr 1 MΩ for the high side; a low amplitude or a current limit for
      the low side (an Rr below 220 Ω at ±4.66 V asks more current than the op-amp gives).
      Today parts outside |Z|/Rr 0.25–4 get OUT_OF_RANGE.

## Phase E — Optional / research
- [ ] 1D-CNN or Siamese network on the raw 360-point signature (this is where PyTorch
      finally enters). Compare against the Random Forest baseline.
