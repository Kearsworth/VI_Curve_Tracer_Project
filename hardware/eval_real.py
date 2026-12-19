"""
eval_real.py — run the trained model on the labelled real captures in hardware/captures/.

  python3 hardware/eval_real.py               # table + summary; exit code 1 if a verdict is wrong
  python3 hardware/eval_real.py --cycles 32
  python3 hardware/eval_real.py --captures <folder>   # another development set (labels.csv + captures)

Each row of hardware/captures/labels.csv names a capture (the text the board prints, e.g. a copy
of tools/last_capture.txt), the settings it was taken with (Rr, front end, zero-cal file) and
what the part really is. Rows with health = zero are zero-cal captures: used, not scored.
tests/test_real_captures.py runs the same rows, so a synth/feature change that breaks a real
verdict fails pytest.

The summary gives 95 % Wilson intervals: with n parts all right, the true accuracy can still be
as low as the lower bound (53/53 -> 93 %). These captures are a development set: synth's board
model was tuned on them, so they are not a held-out test (docs/PLAN.md section 3).

It refuses the held-out folder: that is scored by hardware/heldout.py score, with the frozen models,
the first take of each part only and the tester's final answer (autorange.judge). This script uses
vi_ml/models (which pytest retrains), counts every row and shows the model's verdict alone
(2026-12-10 review).
"""
import argparse
import csv
import os
import sys
import warnings

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CAPTURES = os.path.join(HERE, "captures")
LABELS = os.path.join(CAPTURES, "labels.csv")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "vi_ml"))
import reader  # noqa: E402


def load_labels(path=LABELS):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def wilson(k, n, z=1.96):
    """Wilson score interval (low, high) for k right out of n; z = 1.96 gives 95 %."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def raw_for(row, cycles=16, root=CAPTURES):
    """Raw dict for one labels.csv row, exactly as the board page / reader.py would build it.
    root: the folder that holds the capture files (and the labels.csv that names them)."""
    fe = reader.FrontEnd.case1() if row["frontend"] == "case1" else reader.FrontEnd()
    cap = reader.load_capture(os.path.join(root, row["file"]), max_cycles=cycles)
    kw = {}
    if row["zero_cal"]:
        zcap = reader.load_capture(os.path.join(root, row["zero_cal"]))
        kw["cal_a"], kw["cal_b"] = reader.zero_cal(zcap, fe=fe)
    return reader.frontend_to_raw(cap, Rr=float(row["rr_ohm"]), fe=fe, **kw)


def lockin_z(raw):
    """DUT impedance at the drive frequency (complex ohms): autorange's fitted lock-in, which lost
    serial rows don't pull."""
    import autorange
    return autorange.lockin_z(raw)


def value_text(row, raw):
    """Lock-in value in the model that fits the part: R; C in series with ESR; C parallel to Rleak."""
    z = lockin_z(raw)
    w = 2 * np.pi * float(row["drive_hz"])
    if row["component"] == "R":
        return f"{abs(z):.1f} ohm"
    if row["component"] == "C" and row["fault"] == "leak":
        y = 1 / z
        return f"{y.imag / w * 1e9:.1f} nF || {1 / y.real:.0f} ohm"
    if row["component"] == "C" and z.imag < 0:
        return f"{-1 / (w * z.imag) * 1e9:.1f} nF + {z.real:.0f} ohm"
    return ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cycles", type=int, default=16, help="drive cycles per capture (default 16)")
    ap.add_argument("--captures", default=CAPTURES,
                    help="folder with labels.csv and the captures it names (default hardware/captures)")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=UserWarning)
    import verify

    every = load_labels(os.path.join(args.captures, "labels.csv"))
    if any(r.get("part") for r in every) or os.path.exists(os.path.join(args.captures, "model", "MANIFEST.json")):
        sys.exit(f"{args.captures} is a held-out set: score it with python3 hardware/heldout.py score "
                 "(frozen models, first takes only, the tester's final answer); its report.md lists every capture")
    rows = [r for r in every if r["health"] in ("good", "faulty")]
    wrong = review = 0
    right = {"good": 0, "faulty": 0}
    print(f"{'capture':34s} {'truth':19s} {'verdict':7s} {'p_faulty':>8s} {'type':5s} {'value (lock-in)':>22s}")
    for r in rows:
        raw = raw_for(r, args.cycles, root=args.captures)
        out = verify.verify(raw)
        expect = "GOOD" if r["health"] == "good" else "FAULTY"
        ok = out["verdict"] == expect
        wrong += not ok
        right[r["health"]] += ok
        flag = verify.in_review_band(out)   # the tester would answer REVIEW (autorange.judge)
        review += flag
        truth = f"{r['component']} {r['health']}" + (f" ({r['fault']})" if r["fault"] else "")
        print(f"{r['file']:34s} {truth:19s} {out['verdict']:7s} {verify.p_faulty(out):8.2f} {out['type']:5s} "
              f"{value_text(r, raw):>22s}  {'ok' if ok else 'WRONG'}{'  (review band)' if flag else ''}")
    lo, hi = verify.REVIEW_BAND
    print(f"\n{len(rows) - wrong}/{len(rows)} verdicts correct; {review} in the review band (p_faulty {lo}-{hi})")
    parts = [("all", len(rows) - wrong, len(rows))]
    parts += [(h, right[h], sum(r["health"] == h for r in rows)) for h in ("good", "faulty")]
    print("95 % Wilson interval of the accuracy: " + ", ".join(
        f"{name} {k}/{n} {100 * wilson(k, n)[0]:.1f}-{100 * wilson(k, n)[1]:.1f} %" for name, k, n in parts if n))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
