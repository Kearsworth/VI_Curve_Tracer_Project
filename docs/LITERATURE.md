# LITERATURE.md — External check on the model-choice and soft-fault claims

> Written after a literature search (alphaXiv + Firecrawl, run 2026-09-14) triggered by the
> "Selim et al., 2025" citation in `docs/DESIGN.md`. Read this before changing the
> classifier stack (`train.py`) or the evaluation code (`verify.py`), and before assuming
> the RF-vs-SVM/KNN claim is settled.

> **Update 2026-11-28 — our own numbers below are from September 2026.** Since then there are
> 14 features (the 12 plus `off_slope` and `on_res`, 2026-11-27), the synthetic data covers
> every value with the board's measured imperfections, and the Zener Vz-shift fault became Zener
> leak. Trained on 14,400 samples and scored on 7,200 unseen ones (`python3 vi_ml/eval_synth.py`):
> health 98.4 %, MCC 0.97, type 100 % on good parts, anomaly ROC-AUC 0.83; the weakest soft
> faults are Zener leak 89 %, high-ESR C 90 % and shorted turns 91 %. The MCC /
> confusion-matrix follow-up from §3 is a `docs/ROADMAP.md` Phase C item. **2026-12-02:** most of
> those soft-fault misses were parts whose fault doesn't show at the frequency the tester
> measures them (a high-ESR C that reads as a pure resistor); with every label visible there and
> the board model re-measured: health 99.6 %, MCC 0.99, weakest Zener leak 92 %. After a cross-model
> review the same day (ranging as the tester does it, a datasheet Zener, fixed `off_slope`/`knee_V`):
> health 99.7 %, MCC 0.993, every soft fault ≥ 98 % (Zener leak 99 %).

## 1. Status of the "Selim et al., 2025" citation

`docs/DESIGN.md` §"Why these models" cites "Selim et al., 2025" for the claim that Random
Forest beat SVM/KNN on I-V features. **This could not be verified.** Searches across
arXiv/alphaXiv and Firecrawl's research index + open web (multiple phrasings: "Selim
random forest SVM KNN I-V features", "Selim component health classification", "Selim I-V
curve tracer") returned no matching paper. Either the citation is slightly wrong (wrong
year, misspelled name, or it's a paper not indexed by either search), or it doesn't exist
in the form described.

**Action for whoever wrote it down**: if you have the actual PDF or a DOI, add it here with
the exact reference so it can be checked directly. Until then, treat the claim as
unverified and lean on the studies below instead, which were independently confirmed.

## 2. The closest verified literature: Dieste-Velasco et al.

Two papers solve almost exactly this project's problem — classifying faults in an analog
circuit from a small set of measured features — and are worth citing instead of, or
alongside, the unverified Selim reference.

### 2a. Dieste-Velasco, M.I. (2025). "Soft fault diagnosis in analog electronic circuits
using supervised machine learning." *Integration*, 104, 102482.
https://doi.org/10.1016/j.vlsi.2025.102482

**Pipeline**: Monte Carlo simulation (Cadence OrCAD) of a Sallen-Key band-pass filter,
sweeping each component through its fault range one at a time → 15 classes (14 single soft
faults across 2 capacitors and 5 resistors, ±10–15% deviation, plus nominal) → **6
frequency-domain voltage features** (2 measurement nodes × 3 frequencies: center frequency
and the two ±3 dB points) → 7 classifiers, each Bayesian-hyperparameter-tuned, evaluated
with cross-validation (70/15/15 split for the ANN, 7-fold CV for the rest) → reported via
Accuracy, Precision, Recall, F1, **Matthews Correlation Coefficient (MCC)**, and per-class
TPR/FNR/PPV/FDR from the confusion matrix.

**Results (test data):**

| Classifier | Accuracy | MCC | Note |
|---|---|---|---|
| ANN | 97.92% | 97.76% | best overall |
| SVM | 97.22% | 97.01% | close second |
| KNN | 95.83% | 95.56% | |
| Discriminant Analysis | 95.14% | 94.78% | |
| **Random Forest** | **93.06%** | **92.52%** | train acc. 99.39% → clear overfitting |
| Decision Tree | 88.89% | 88.04% | |
| Naive Bayes | 86.11% | 85.05% | independence assumption hurts it |

Hardest classes: the resistor faults (R4/R5, low and high) — attributed to feature-space
overlap. Capacitor faults and nominal were classified almost perfectly by every model.

### 2b. Dieste-Velasco et al. (2026). "Identification of Simultaneous Soft Faults in Analog
Circuits Using a Hybrid PSO-Machine Learning Approach." *Circuits, Systems, and Signal
Processing* (Springer).

Extends 2a from single faults to **simultaneous** two-component faults (83 combined-fault
classes + nominal, 8,300 samples, same 6-feature extraction). Two hybrid pipelines:

- **RF → PSO**: Random Forest with Bayesian-tuned hyperparameters, then PSO fine-tunes
  `NumLearningCycles`/`MinLeafSize` in a ±10% window (200 particles, 15 iterations).
  Train 98.24% → **test 86.43%**, MCC 86.26% — overfits, same pattern as 2a's plain RF.
- **PSO → ANN → grid search**: PSO picks the hidden-layer size (8–20 neurons), grid search
  refines it ±10%, trained with Scaled Conjugate Gradient. Train 94.26% → **test 93.01%**,
  MCC 92.93% — generalizes much better, and gets 39 of the 83 classes to 100% accuracy vs.
  7 for RF-PSO.

The authors explicitly note "a notable lack of studies addressing... simultaneous soft
faults" — this is a genuinely under-explored angle, relevant if soft-fault work here ever
extends past single-component faults.

## 3. What this means for our decisions

**Model choice (CLAUDE.md §6.4, DESIGN.md "Why these models").** In this independent,
closely-related study, ANN and SVM beat Random Forest on soft-fault classification, and RF
showed a visible train/test overfitting gap (99.39% → 93.06%) that our own docs don't
currently check for. This doesn't mean switch away from RF — explainability via feature
importance and low tuning cost are real, project-relevant advantages Dieste-Velasco's
benchmark doesn't score on — but it does mean:

- The "RF beats SVM/KNN" framing in DESIGN.md should be presented as *our* trade-off
  choice (explainability + low tuning), not as a literature-settled fact — the nearest
  verified comparable study found the opposite ranking.
- Our own RF should be checked for the same overfitting pattern (train vs. test accuracy
  gap), which the current pipeline doesn't report separately.
- Before adding new soft-fault features (ROADMAP Phase C), a cheap first experiment is to
  run ANN and SVM on the *existing* 12 features and compare per-fault recall against RF,
  specifically on the three known-weak soft faults. If the literature's pattern holds here
  too, that's a lower-cost win than engineering new features.
  *Run 2026-11-28 (`vi_ml/compare_models.py`, 14 features, 300 training samples per class,
  each model tuned by 5-fold CV, scored on 7,200 unseen synthetic samples): the pattern does
  **not** hold here.* RF 97.3 %
  (MCC 0.94), gradient boosting 97.3 %, SVM (RBF) 95.8 %, MLP 95.6 %. SVM and MLP are weakest
  on a soft fault (Zener leak 68 % / 44 % against RF's 81 %), and each gets one of the 52 real
  captures wrong where RF gets none. A likely reason, not tested: our soft faults hinge on a
  threshold in one physical feature (`off_slope` for Zener leak, `on_res` for degraded parts),
  which trees split on directly, while Dieste-Velasco's 6 frequency-domain magnitudes are
  smooth inputs that suit kernels. RF's train/CV gap is 99.5 % / 97.3 %, as the paper warns,
  but its unseen accuracy is still the best.

**Evaluation depth.** This project currently reports headline accuracy numbers (97.8%
health, ~100% type, 0.87 anomaly AUC) plus ad-hoc per-fault recall for the known weak
faults. Both Dieste-Velasco papers use confusion-matrix-derived per-class metrics (TPR,
FNR, PPV, FDR) and MCC as standard practice for this exact kind of problem. Adopting the
same reporting (even just MCC + a saved confusion matrix from `verify.py`/`demo.py`) would
put our results in a form directly comparable to the field, and would surface train/test
overfitting the way a single accuracy number doesn't.

**Soft faults and hybrid approaches.** ROADMAP Phase C's "confidence review band" idea is
directly precedented — it's the same instinct behind the two-stage RF→PSO and PSO→ANN
pipelines above, and behind an earlier cited approach (Bilski) that splits easy/hard cases
before classification. This is reassuring: it's a known-good pattern in this literature,
not a novel unproven idea.

**Isolation Forest / anomaly-only path.** No literature was found for one-class anomaly
detection on V-I *signature shape* (time/phase-domain geometry) specifically. What exists
under "anomaly detection + electronics" is almost entirely image-based (SEM/wafer visual
defect detection, IC inspection) or sensor time-series (photovoltaic arrays, industrial
condition monitoring) — a different modality. This isn't a warning sign about the
approach; it means there's no existing baseline to benchmark against, which is worth
stating plainly as a gap in the final report rather than implying it's well-established.

## 4. How our pipeline flow compares (for quick orientation, human or Claude Code)

```
Dieste-Velasco (2a/2b):
  circuit simulation (Monte Carlo, one/two components off-nominal)
      -> 6 frequency-domain voltage features (2 nodes x 3 frequencies)
      -> bake-off across 7 classifiers, each Bayesian/PSO-tuned
      -> confusion matrix + MCC + per-class TPR/FNR/PPV/FDR

This project (CLAUDE.md §3):
  ESP32 DAC/ADC (or loopback) -> raw {v, i, phase, A, Rr}
      -> calibrate.py: 360-point phase-indexed resample + common-factor normalize
      -> features.py: 12 (now 14) interpretable time/phase-domain geometric features
      -> train.py: RF (health/type) + Isolation Forest (anomaly), model choice fixed up front
      -> verify.py: verdict (good/faulty, type, confidence, anomaly flag)
```

Structural differences worth being deliberate about, not accidental:

- **Feature domain**: their features are frequency-domain (magnitude/phase at fixed
  frequencies); ours are time/phase-domain (shape of the traced loop). Different
  information, not directly substitutable — this is a reason our numbers won't be
  perfectly comparable to theirs even after matching evaluation style.
- **Model selection**: they run a multi-classifier bake-off per problem; we picked RF/IF up
  front based on non-benchmarked reasoning (see §3 above) and haven't run a bake-off on our
  own feature set yet.
- **Evaluation**: they report MCC + confusion-matrix-derived per-class metrics as standard;
  we currently report aggregate accuracy plus informal per-fault recall.

## 5. Suggested follow-ups (tie back to `docs/ROADMAP.md` Phase C)

- Run ANN and SVM against the current RF on the existing 12-feature set, focused on the
  three known-weak soft faults (degraded diode, Zener Vz-shift, leaky cap). Cheap to try,
  directly motivated by §3. *(2026-11-28: 14 features now, and the weakest classes are Zener
  leak, shorted turns and high-ESR C — see the update at the top.)*
- Add MCC and a saved confusion matrix to `verify.py`/`demo.py`'s evaluation output.
- Track train-vs-test accuracy gap for the RF model to catch the overfitting pattern seen
  in both Dieste-Velasco papers before it shows up as a real-hardware surprise.
- If real citation details for "Selim et al., 2025" turn up later, replace this section's
  caveat with the actual reference and reconcile it against the numbers here.

## 6. References

- Dieste-Velasco, M.I. (2025). Soft fault diagnosis in analog electronic circuits using
  supervised machine learning. *Integration*, 104, 102482.
  https://doi.org/10.1016/j.vlsi.2025.102482
- Dieste-Velasco, M.I. et al. (2026). Identification of Simultaneous Soft Faults in Analog
  Circuits Using a Hybrid PSO-Machine Learning Approach. *Circuits, Systems, and Signal
  Processing* (Springer). https://doi.org/10.1007/s00034-026-03531-4
- "Selim et al., 2025" (cited in `docs/DESIGN.md`) — **unverified**, see §1.

## 7. V-I loop / Lissajous-signature technique vs. similar work

> Run via the `compare-similar-work` skill, 2026-09-15, WebSearch/WebFetch only (no
> Firecrawl/alphaXiv connected this session). Scope: specifically the *time/phase-domain
> V-I loop shape* as the classification input — 360-point phase-indexed resampling +
> common-factor normalization + 12 hand-crafted geometric features (signed_area, abs_area,
> slope0, phaseVI, aspect, knee_V, symmetry, rms_radius, n_segments, peakV, peakI,
> spread_ratio) + RF/Isolation Forest. This is a different angle from §1-3 above, which
> covered the *classifier choice* using Dieste-Velasco's *frequency*-domain features — this
> section checks the loop-shape/feature-engineering choice itself, which that search didn't
> touch.

### Matches / well-supported

- **Geometric features extracted from a Lissajous-style curve, fed to an ML classifier, is
  a validated pattern** — just not yet found validated in this project's exact domain.
  Eddy-current testing (ECT) does this on magnetic-field-response Lissajous figures: a
  feature-extraction method computing 4 geometric parameters (**amplitude, width, angle,
  symmetry**) from the figure, evaluated with ML classifiers via ROC-AUC, MCC, and
  F-Measure (D'Angelo & Laracca, *Fast Eddy Current Testing Defect Classification Using
  Lissajous Figures*, IEEE, and a related 2016 low-definition-Lissajous ECT paper — full
  text of both blocked, see Unverifiable claims below, but the method description is
  consistent across independent IEEE/ScienceDirect/ResearchGate/Semantic Scholar listings).
- **V-I trajectory shape as an identity "signature" is an established idea**, not a novel
  unproven one — it's the core technique behind non-intrusive load monitoring (NILM),
  where V-I trajectory shape identifies which appliance is running from mains
  measurements. Different problem setting (see Genuinely different, below) but the same
  root idea this project is built on.
- Time/phase-domain feature engineering (rather than raw points) for small-data
  classification matches broadly standard practice, consistent with this project's own
  stated rationale in `docs/DESIGN.md`.

### Where the similar work is better

- **Evaluation rigor, again, from a second independent domain.** The ECT Lissajous work
  reports ROC-AUC, MCC, and F-Measure — the same gap already flagged in §3 from
  Dieste-Velasco's frequency-domain work, now corroborated by a completely different
  physical domain using the *same* geometric-Lissajous-feature technique this project
  uses. Two independent literatures agree on richer evaluation than this project's current
  headline-accuracy-plus-informal-recall reporting. This raises the priority of the
  existing ROADMAP Phase C item to add MCC + a saved confusion matrix — it's no longer
  only motivated by one paper.
- **The most directly on-topic paper by title could not be verified.** "Identification of
  Electronic Components based on VI Curves using Machine Learning" (ResearchGate, 2024) is
  the single closest title match to this entire project — same problem (V-I curves →
  ML → component identification) — but WebFetch returned HTTP 403 and no free full-text
  copy was found in this search. Its actual features, classifiers, and accuracy are
  **unknown**, not confirmed-and-agreeing or confirmed-and-disagreeing. This is now a
  second unresolved citation-verification gap for the project (after "Selim et al.," §1) —
  worth actually obtaining full text before citing it either way.

### Where this project's approach is better / more suited to its constraints

- **Automation.** The two closest comparable *open-hardware* projects found — both
  ESP32/microcontroller-based, both driving a DAC sine into a DUT and tracing a V-I curve —
  stop at raw curve capture/display and rely on a **human visually overlaying** a known-good
  curve against a test curve:
  - `rtek1000/Curve-Tracer-ESP32` (GitHub) — ESP32 DAC + 74HC4067 muxing, explicitly
    "Work in progress, just demonstrative, not functional" with no documented
    classification or comparison algorithm at all.
  - A microcontroller-based curve tracer on Hackaday.io — DAC-driven sine, dual op-amp
    V/X and I/Y sensing into an oscilloscope-style XY display, with a "save a curve, then
    compare visually against a new one" feature — explicitly **no algorithmic
    classification or ML across any of its five documented versions**.

  Neither has anything resembling this project's automated 360-point resample →
  12-feature → RF/Isolation-Forest pipeline. In the publicly visible hobbyist
  curve-tracer space, this project's ML automation is a genuine, stated differentiator —
  not an assumption.
- **Feature richness for this specific signal.** The ECT work's 4 generic geometric
  features (amplitude/width/angle/symmetry) wouldn't capture this project's
  electronics-specific cues — e.g. `knee_V` (diode forward-conduction knee) and
  `n_segments` (direction-change count) have no obvious ECT equivalent, because they
  encode physics (a semiconductor junction turning on) that a magnetic-field Lissajous
  figure doesn't have.

### Genuinely different, not better-or-worse

- **NILM's V-I trajectory work** identifies *appliance type* from *mains-level*
  measurements — different signal chain, different noise/loading conditions, generally no
  single controlled clean sine excitation isolated to one DUT the way this project drives
  one component directly. Related root idea, not a directly benchmarkable comparison.
- **ECT's Lissajous figures** come from an induced *magnetic field response*, not an
  electrical V-I loop — the geometric-feature-extraction *technique* transfers as a
  validated pattern, but the specific feature definitions (amplitude/width/angle/symmetry)
  don't map onto this project's electrical quantities directly.

### Unverifiable claims

- "Identification of Electronic Components based on VI Curves using Machine Learning"
  (ResearchGate, 2024) — found by title only; WebFetch blocked (403); no free full text
  located. **Do not cite its methods or numbers as confirmed** until the actual paper is
  obtained. **Read on 2026-12-09: see §8.**
- D'Angelo & Laracca ECT Lissajous papers (IEEE Xplore / ScienceDirect / ResearchGate) —
  full text blocked on every host tried (403 / image-only PDF). The "4 geometric features
  + ROC-AUC/MCC/F-Measure" description is consistent across multiple independent search
  listings, which gives reasonable confidence in the qualitative method — but no specific
  accuracy numbers were confirmed from primary text, so none are reported here.

### Concrete next steps (cheapest first)

1. Get real access to "Identification of Electronic Components based on VI Curves using
   Machine Learning" (ResearchGate, 2024) — via institutional/library access or ask
   Dr. Wathis — it's the single most directly on-topic paper found and remains unread. **Done 2026-12-09 (§8): it measures repeatability
   on 3 classes with random CV, so it is related work, not a benchmark.**
2. When implementing the existing ROADMAP Phase C item (MCC + confusion matrix in
   `verify.py`/`demo.py`), note it's now motivated by *two* independent literatures using
   this same Lissajous/geometric-feature technique, not one.
3. State the automation gap explicitly in any report/thesis writeup: the closest public
   ESP32/microcontroller curve-tracer projects found rely on manual visual curve
   comparison; this project's RF/Isolation-Forest automation is ahead of what's publicly
   documented in that space, not merely different from it.
4. (Exploratory, lower priority) Skim NILM V-I-trajectory literature for additional
   geometric feature ideas beyond the current 12 — a mature field built on the same root
   idea, potentially useful specifically for the soft-fault weak spots already tracked in
   Phase C.

## 8. Evaluation design vs. similar work (2026-12-09)

> Run via the `compare-similar-work` skill, 2026-12-09, with Firecrawl (web and research
> index) and alphaXiv. Scope: how this project plans to show it works on real hardware
> (`docs/PLAN.md` §3 and §8):
> - the 53 real captures are a development set;
> - the model is frozen;
> - a held-out real set follows: ~120 parts, labels fixed before measuring, ≥ 20 per type,
>   faults emulated from good parts plus resistors;
> - parts are scored through the tester's own `auto` flow, with REVIEW and OUT_OF_RANGE
>   counted separately;
> - the result is a confusion matrix with 95 % Wilson intervals.
>
> This is not the classifier choice (§1–3) or the loop features (§7).

### The 2024 V-I curves paper, now read (closes §7's open item)

**Source.** Khan, Khan, Jadoon, Ahmed, "Identification of Electronic Components based on VI
Curves using Machine Learning", Proc. 1st ICCSI, July 2024. Read in full from the authors'
upload on ResearchGate.

**What they did:**
- **Measurement:** an NI ELVIS two-wire V-I analyzer, DC sweep 0–6 V in 0.6 V steps, ±40 mA.
- **Data:** three classes (resistor, silicon diode, germanium diode), 100 samples each, 300 rows
  in total. The paper does not say how many physical parts the 100 samples came from.
- **Features:** five summary statistics of the curve (mean, max, standard deviation,
  skewness, RMS).
- **Models:** a decision tree and logistic regression.
- **Evaluation:** random 5-fold cross-validation only. The decision tree reaches 100 %,
  logistic regression 99.14 %.
- **Not covered:** good/faulty, reactive parts (a DC sweep shows no C/L loop), a test set split
  by part, intervals.

**For this project:** it is the closest prior work by topic: a V-I curve, then features, then
a tree classifier. Its task is much easier than ours: 3 types and identification only. Ours has
6 types, health plus type, any value, and an AC drive so C/L trace loops. Its 100 % comes from
random CV over samples that may be repeats of a few parts. That measures repeatability, not
new parts, so it is not a benchmark to compare against. Cite it as related work only.

### Matches / well-supported

- **The physical unit is the test unit.** Silva 2026 (arXiv 2611.39203, read in full) builds a
  "leakage-safe" motor-current benchmark.
  - Every recording goes to exactly one split, checked automatically.
  - Statistics use recordings as the unit: bootstrap and McNemar over recordings, not windows.
  - It cites that random splits sharing recordings or operating conditions inflate results.
    On that dataset one method reported 99.8 % with vibration but 76 % with current, and a
    leakage-free pipeline fell to 67 % under leave-one-load-out.

  This project's equivalent is the part: each held-out part counts once.
- **Fix the protocol before the results exist.** Silva publishes the full protocol "so that
  the methodology is fixed before the remaining results are known". That is the same idea as
  our model freeze plus labels written before measuring.
- **Abstention is reported, not hidden.** Silva's interface has an explicit "insufficient
  evidence" option and reports selective-prediction metrics. Our REVIEW answer is the same
  idea, and counting it separately matches that practice.
- **The sim-to-real gap is real and only real data measures it:**
  - **Converter paper:** T-type three-level converter fault detection with a lightweight
    simulation-transfer network (PMC12987192, passages read). A model pre-trained on idealised
    simulation scored **73 %** on the real converter directly. Fine-tuning on 5 % of the real
    samples brought it to 99–100 %.
  - **Moriz et al. 2026** (arXiv 2611.21365, read in full): models trained on synthetic data
    lose more on real data than their ensemble uncertainty predicts, a "systematic shared
    error".
  - **Blakely 2026** (arXiv 2610.38786, abstract and introduction only): simulator detection
    rates do not carry over to a real plant in absolute terms, although method rankings
    correlate.

  Our synth randomises measured board imperfections, which may be why 53/53 holds. Only a
  held-out real test shows how big our gap is.

### Where the similar work is better

1. **Named shift scenarios.** Silva scores in-domain, interpolation and extrapolation
   separately.
   - **Our version of the same split:**
     - component values that are in the development set vs. new values;
     - parts that `auto` ranges at 1 kHz vs. below it;
     - a fresh board state (another day, after a power cycle).
   - **Why it matters:**
     - 63 of the 64 non-zero development captures are at 1 kHz. The other is a resistor at
       50 Hz from the retired polling sketch.
     - So no real part has been measured at a frequency `auto` picks below 1 kHz.
     - Only some C and L values range there (`synth.tester_range`, edges found by bisection;
       corrected twice on 2026-12-10: this line first said only C from about 1.5 µF, then gave
       edges from a 12 % grid). 333 Hz fills the gaps between Rr steps: C 3.18–7.96 nF,
       31.8–79.6 nF, 318–362 nF and 1.45–4.34 µF; L 70.0–79.6 mH, 318–796 mH and 3.18–7.96 H.
       C 4.34–15.9 µF ranges at 91 Hz, and bigger C lower still. R, diodes, LEDs and Zeners
       always range at 1 kHz.
   - **Gap in our plan:** `docs/PLAN.md` §8 asks for ≥ 20 parts per type but did not name these
     strata.
2. **Calibration and coverage.** Silva reports expected calibration error and risk-coverage
   (AURC). We report how many parts fall in REVIEW, but not how accuracy changes with the
   band's width. With ~120 parts a reliability curve is crude, but a coverage-accuracy table
   (bands 0.3–0.7, 0.2–0.8, none) is cheap.
3. **Paired tests for model variants.** Silva compares models with McNemar on the same
   recordings. If a later model (after the MCP3208, a synth fix) is compared on the held-out
   set, the comparison should be McNemar on the same parts, not two separate percentages.
4. **A real-data fallback, planned in advance.** The converter paper shows that a few real
   samples can close a large gap. If our held-out test shows a systematic miss (for example
   chokes at Q 2–8, which synth does not cover), the fix is:
   - a documented synth change, or a small real-data mix (ROADMAP Phase B);
   - scored on a **new** held-out batch, never by re-scoring the same parts as if still
     unseen.

### Where this project's approach is better

- **Than the BJT amplifier study** ("Theoretical investigation and practical validation of AI
  based fault detection in BJT amplifier circuits", PMC12675604, passages read):
  - It scores its Random Forest with a single random 80/20 split over rows (`train_test_split`,
    640,000 rows), reporting 98.7 % "through simulation, hardware, and hybrid data sets".
    A split over rows lets measurements of the same physical setup land in both train and test.
  - It reports 98.7 % next to a confusion matrix described as a perfect diagonal.
  - Its hardware data vary the collector and emitter resistors by swapping in 20 carbon
    resistors of one nominal value each (4.7 kΩ and 3.3 kΩ, ±5 %). That is close to our
    resistor-built faults.

  Our plan keeps real data out of training, splits by part, fixes labels first and reports
  intervals.
- **Than the 2024 V-I paper:** random CV on 300 samples, no interval. We separate the
  development set from the held-out test and print Wilson intervals (`eval_real.py`).
- **Small n stated as small:** none of the papers read gives an interval on a real-hardware
  number. Ours puts the limit in the headline: 53/53, 93–100 %.

### Genuinely different, not better or worse

- The motor and converter work diagnoses one machine under many operating conditions, with
  thousands of windows. We diagnose many different parts with one tester, and a part is
  expensive to make: ~120 is what fits in the time left. With n that small, the honest answer
  is an interval, not more decimals.
- Their "operating condition" (load, speed) maps to our part value and the drive frequency
  `auto` picks. The analogy is loose.

### Unverifiable claims

- **Sabapathi, Avaninathan, Kumar 2023,** "Use of V-I curve in identifying faulty components in
  an Electronic Circuit Board" (IConSCEPT 2023, DOI 10.1109/IConSCEPT57958.2023.10170353): no
  full text or abstract reachable. Its method is unknown; the 2024 paper describes it only as
  locating faulty parts from V-I curves.
- **"Fuzzy classifier for fault diagnosis in analog electronic circuits":** says it was
  "validated using simulated data and the real time data for a benchmark analog circuit". Only
  the abstract is available; how the real data were split is unknown.
- **Blakely 2026:** only the abstract and introduction were read, 90 of 1,557 lines. Nothing
  beyond the abstract's claims is used here.

### Concrete next steps (cheapest first)

1. **Strata in the held-out plan** (`docs/PLAN.md` §8, done 2026-12-09): report by type ×
   {value in the development set / new value} and {ranged at 1 kHz / below}.
   - The "below" group: a 47 nF C ranges at 333 Hz (Rr 10k) and the 10 µF film C at 91 Hz,
     both on the parts list; a 2.2 µF film C adds 333 Hz at Rr 220.
   - The listed 1 µF and the 47/100/220 mH inductors range at 1 kHz.
   - None is on hand yet (`docs/PLAN.md` §7).
2. **Part as the unit:**
   - score each part's first held-out capture in the main table;
   - put the repeat-on-another-day captures in a separate repeatability table;
   - never add repeats to n.
3. **Two extra tables in the held-out report:**
   - coverage vs. accuracy for REVIEW bands 0.3–0.7, 0.2–0.8 and none;
   - per-class confusion.
4. **McNemar on paired parts** whenever two model versions are compared on held-out parts.
5. **After a fix prompted by the held-out result:** report the frozen model's numbers as the
   result, and score the fix on a new batch of parts.
