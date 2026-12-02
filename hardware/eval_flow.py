"""R, C and L through the tester's whole ranging flow, with board noise in every reading (2026-12-02).

`vi_ml/eval_synth.py` scores the model at the point `synth.tester_range` reaches from noise-free
readings. On the board each reading is a noisy capture: a big C read at Rr 1k is a few % of
the signal, its angle can be far off, and the plan built on it can be too. This draws parts the
way synth does (`synth._draw_linear`) and runs the flow `hardware/autorange.main` runs:
  1. a 1 kHz probe, with the nonlinearity check;
  2. `synth.tester_range` with `measure` = a synthetic board capture + `autorange.lockin_z`;
  3. `autorange.judge` on the last capture at the chosen point.

Parts whose label can't show where the tester ends up (a high-ESR C that is a plain resistor at
1 kHz) are counted apart. synth leaves them out of training, and the tester reports them as R.

  python3 hardware/eval_flow.py              # 200 parts per class (~3 min)
  python3 hardware/eval_flow.py --n 500 --seed 3
"""
import argparse
import collections
import os
import sys
import warnings

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "vi_ml"))
sys.path.insert(0, HERE)
import autorange  # noqa: E402
import synth  # noqa: E402
import verify  # noqa: E402

CLASSES = [("R", None), ("C", None), ("C", "esr"), ("C", "leak"),
           ("L", None), ("L", "dcr"), ("L", "shorted_turns")]
G = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)


def one_part(comp, fault, rng, replans=2):
    """(verdict, label visible where the tester measured, (F, Rr)) for one drawn part."""
    p, _ = synth._draw_linear(comp, fault, rng)
    raws = {}

    def capture(f, rr):
        A, drive = synth.draw_drive(rng)
        v, i = synth._linear_at(comp, p, f, rr, A, G, drive)
        raws[(f, rr)] = synth.board_capture(v, i, rr, f, A, rng)
        return raws[(f, rr)]

    probe = capture(1000.0, synth.DEFAULT_RR)
    if autorange.is_nonlinear(probe):                  # noise read as a diode: plan for a diode
        F, Rr = synth.DEFAULT_F, synth.DEFAULT_RR
    else:
        seen = {(1000.0, synth.DEFAULT_RR): autorange.lockin_z(probe)}

        def measure(f, rr):
            if (f, rr) not in seen:
                seen[(f, rr)] = autorange.lockin_z(capture(f, rr))
            return seen[(f, rr)]

        F, Rr = synth.tester_range(measure, replans=replans)
    raw = raws[(F, Rr)]
    verdict = autorange.judge(raw, verify.verify(raw))["verdict"]
    return verdict, synth.visible_at(comp, fault, synth._z_linear(comp, p, F)), (F, Rr)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=200, help="parts per class (default 200)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-replan", action="store_true", help="skip the re-plan step (to compare)")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=UserWarning)
    rng = np.random.default_rng(args.seed)
    print(f"{args.n} parts per class through the ranging flow, noisy readings, seed {args.seed}"
          + (" (no re-plan step)" if args.no_replan else ""))
    print(f"{'class':18} {'right':>7} {'REVIEW':>7} {'wrong':>7} {'OUT_OF_RANGE':>13}   label hidden at F (R reported)")
    for comp, fault in CLASSES:
        seen, hidden = collections.Counter(), collections.Counter()
        for _ in range(args.n):
            verdict, visible, _ = one_part(comp, fault, rng, 0 if args.no_replan else 2)
            (seen if visible else hidden)[verdict] += 1
        n = sum(seen.values()) or 1
        want = "GOOD" if fault is None else "FAULTY"
        wrong = sum(v for k, v in seen.items() if k in ("GOOD", "FAULTY") and k != want)
        h = sum(hidden.values())
        print(f"{comp + ' ' + (fault or 'good'):18} {seen[want] / n:7.1%} {seen['REVIEW'] / n:7.1%} "
              f"{wrong / n:7.1%} {seen['OUT_OF_RANGE'] / n:13.1%}   "
              f"{h / args.n:5.1%}" + (f" {dict(hidden)}" if h else ""))


if __name__ == "__main__":
    main()
