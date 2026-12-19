"""Every part type through the tester's whole ranging flow, with board noise in every reading (2026-12-02;
diodes, LEDs and Zeners since 2026-12-10).

`vi_ml/eval_synth.py` scores the model at the point `synth.tester_range` reaches from noise-free
readings. On the board each reading is a noisy capture: a big C read at Rr 1k is a few % of
the signal, its angle can be far off, and the plan built on it can be too. This draws parts the
way synth does (`synth._draw_linear`) and runs `autorange.auto_flow`, the code `autorange.main`
runs on the board, with a synthetic board capture for every reading:
  1. a 1 kHz probe at the Rr the jumper is on (--start), with the nonlinearity check;
  2. `synth.tester_range` with `measure` = a capture + `autorange.lockin_z`;
  3. `autorange.judge` on the last capture at the chosen point.

Parts whose label can't show where the tester ends up (a high-ESR C that is a plain resistor at
1 kHz) are counted apart. synth leaves them out of training, and the tester reports them as R.

Diodes, LEDs and Zeners are drawn exactly as synth draws them for training (`synth._nonlinear_ideal`),
then measured wherever the flow takes them. synth trains them at 1 kHz with Rr 1k; the last column
says how many ended there (a part that looked linear at the probe is ranged as an R, C or L).

  python3 hardware/eval_flow.py              # 200 parts per class (~4 min)
  python3 hardware/eval_flow.py --n 500 --seed 3 --only linear
  python3 hardware/eval_flow.py --start 100000   # the jumper left on Rr 100k by the last part
"""
import argparse
import collections
import os
import sys
import warnings
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "vi_ml"))
sys.path.insert(0, HERE)
import autorange  # noqa: E402
import synth  # noqa: E402
import verify  # noqa: E402

CLASSES = [("R", None), ("C", None), ("C", "esr"), ("C", "leak"),
           ("L", None), ("L", "dcr"), ("L", "shorted_turns")]
NONLINEAR = [(comp, fault) for comp in ("D", "LED", "Z")
             for fault in (None, *(f for f in synth.FAULTS[comp] if f not in ("open", "short")))]
G = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)


NOMINAL = {rr: rr for rr in synth.RR_OPTIONS}      # synth's Rr values, as synth trains with them


def one_part(comp, fault, rng, replans=2, start=synth.DEFAULT_RR):
    """(verdict, label visible where the tester measured, (F, Rr)) for one drawn part."""
    p, _ = synth._draw_linear(comp, fault, rng)

    def capture_at(f, rr):
        A, drive = synth.draw_drive(rng)
        v, i = synth._linear_at(comp, p, f, rr, A, G, drive)
        raw = synth.board_capture(v, i, rr, f, A, rng)
        return None, None, raw, autorange.lockin_z(raw), autorange.current_thd(raw)

    _, _, raw, _, _, F, Rr, _ = autorange.auto_flow(capture_at, start, NOMINAL, lambda want, now: None,
                                                    log=lambda msg: None, replans=replans)
    verdict = autorange.judge(raw, verify.verify(raw))["verdict"]
    return verdict, synth.visible_at(comp, fault, synth._z_linear(comp, p, F)), (F, Rr)


def draw_nonlinear(comp, fault, rng):
    """(I(V), series R, A) of a diode, LED or Zener drawn exactly as synth draws it for training:
    synth._nonlinear_ideal, whose one load-line solve is watched for the part's current function."""
    A, drive = synth.draw_drive(rng)
    vs = A * (np.sin(G) + sum(h * np.sin(k * G + ph) for k, h, ph in drive))
    got, solve = {}, synth._solve_loadline

    def watch(Vs, Rtot, cur_fn, *a, **kw):
        got.update(cur=cur_fn, rs=Rtot - synth.DEFAULT_RR)
        return solve(Vs, Rtot, cur_fn, *a, **kw)
    with mock.patch.object(synth, "_solve_loadline", watch):
        synth._nonlinear_ideal(comp, fault, rng, A, vs)
    return got["cur"], got["rs"], A


def one_nonlinear(comp, fault, rng, start=synth.DEFAULT_RR):
    """(verdict, (F, Rr)) for one drawn diode/LED/Zener. The drive amplitude stays the part's for all
    its readings (a knee near A mustn't come and go between them); harmonics and noise are new each time."""
    cur, rs, A = draw_nonlinear(comp, fault, rng)

    def capture_at(f, rr):
        _, drive = synth.draw_drive(rng)
        vs = A * (np.sin(G) + sum(h * np.sin(k * G + ph) for k, h, ph in drive))
        i, _ = cur(synth._solve_loadline(vs, rr + rs, cur))
        raw = synth.board_capture(vs - i * rr, i, rr, f, A, rng)
        return None, None, raw, autorange.lockin_z(raw), autorange.current_thd(raw)

    _, _, raw, _, _, F, Rr, _ = autorange.auto_flow(capture_at, start, NOMINAL, lambda want, now: None,
                                                    log=lambda msg: None)
    return autorange.judge(raw, verify.verify(raw))["verdict"], (F, Rr)


def _rates(seen, want):
    n = sum(seen.values()) or 1
    wrong = sum(v for k, v in seen.items() if k in ("GOOD", "FAULTY") and k != want)
    return (f"{seen[want] / n:7.1%} {seen['REVIEW'] / n:7.1%} {wrong / n:7.1%} "
            f"{seen['OUT_OF_RANGE'] / n:13.1%}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=200, help="parts per class (default 200)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-replan", action="store_true", help="skip the re-plan step (to compare)")
    ap.add_argument("--start", type=float, default=synth.DEFAULT_RR, choices=synth.RR_OPTIONS,
                    help="nominal Rr the jumper is on at the first reading (default 1000, where synth starts)")
    ap.add_argument("--only", choices=("linear", "nonlinear"), help="R/C/L only, or D/LED/Z only")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=UserWarning)
    rng = np.random.default_rng(args.seed)
    print(f"{args.n} parts per class through the ranging flow, noisy readings, seed {args.seed}"
          + (" (no re-plan step)" if args.no_replan else "")
          + (f", first reading at Rr {args.start:g}" if args.start != synth.DEFAULT_RR else ""))
    if args.only != "nonlinear":
        print(f"{'class':18} {'right':>7} {'REVIEW':>7} {'wrong':>7} {'OUT_OF_RANGE':>13}   label hidden at F (R reported)")
        for comp, fault in CLASSES:
            seen, hidden = collections.Counter(), collections.Counter()
            for _ in range(args.n):
                verdict, visible, _ = one_part(comp, fault, rng, 0 if args.no_replan else 2, args.start)
                (seen if visible else hidden)[verdict] += 1
            h = sum(hidden.values())
            print(f"{comp + ' ' + (fault or 'good'):18} {_rates(seen, 'GOOD' if fault is None else 'FAULTY')}   "
                  f"{h / args.n:5.1%}" + (f" {dict(hidden)}" if h else ""))
    if args.only != "linear":
        print(f"{'class':18} {'right':>7} {'REVIEW':>7} {'wrong':>7} {'OUT_OF_RANGE':>13}   at 1 kHz with Rr 1k")
        for comp, fault in NONLINEAR:
            seen, home = collections.Counter(), 0
            for _ in range(args.n):
                verdict, (F, Rr) = one_nonlinear(comp, fault, rng, args.start)
                seen[verdict] += 1
                home += (F, Rr) == (synth.DEFAULT_F, synth.DEFAULT_RR)
            print(f"{comp + ' ' + (fault or 'good'):18} {_rates(seen, 'GOOD' if fault is None else 'FAULTY')}   "
                  f"{home / args.n:5.1%}")


if __name__ == "__main__":
    main()
