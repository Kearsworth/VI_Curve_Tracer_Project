"""
same_pin.py — the 333 Hz value test with both ADC pins on one divider output
(docs/research/2026-12-02_adc_error.md §4 step 2; the bench steps are in docs/NEXT_BOARD_SESSION.md).

In the normal wiring, P1 (node A's divider) goes to GPIO34 and P2 (node B's divider) to GPIO35, and the
ADC switches between them every 10 µs. In this test both pins read one divider output: P1 first, then
P2, then P1 again. The A-B-A order lets a slow, steady drift of the drive cancel. Within a burst the
ADC then switches between two equal voltages. Each pin measures both levels, so the pin's own gain and
the firmware's trapezoid alignment cancel:

    k = (P2 amplitude / gain_b) / (P1 amplitude / gain_a),    R = Rr (1/k − 1)

This is computed per pin and per frequency, from the drive-frequency amplitudes (not phasors: the
phase labels' origin moves from burst to burst). The mean of each P1 run is interpolated to the time
of each P2 burst, and the ± is the standard error with the P1 runs' own error in it.

How to read the result:
- Z back at the meter value where the normal wiring reads low (−0.65 % at 333 Hz): the error comes from
  switching between two unequal inputs.
- Z still low: look at the ADC's static transfer, or at something before the pins.

On the board page, `samepin P1` or `samepin P2` saves the bursts under tools/sweep/<time>_samepin_P1 or
_samepin_P2. Then:

  python3 hardware/same_pin.py tools/sweep/*_samepin_* --ref 988
  python3 hardware/same_pin.py tools/sweep/*_samepin_* --ref 988 --normal tools/sweep/<time>_R988
"""
import argparse
import glob
import os
import re
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import reader  # noqa: E402

STATE = re.compile(r"samepin_(P1|P2)$", re.IGNORECASE)
BURST = re.compile(r"^([0-9.]+)Hz_(\d+)\.txt$")
PINS = (("p35", "GPIO35"), ("p34", "GPIO34"))


def phasors(cap):
    """Drive-frequency phasors, in counts, of the two columns (GPIO34, GPIO35) over whole cycles.

    Least squares on [1, sin, cos] of the drive-phase labels: x = |p| sin(phase + angle(p))."""
    sl = reader._whole_cycle_slice(cap.phase)
    ph = cap.phase[sl]
    basis = np.column_stack([np.ones_like(ph), np.sin(ph), np.cos(ph)])
    coef = np.linalg.lstsq(basis, np.column_stack([cap.adc_v[sl], cap.adc_i[sl]]), rcond=None)[0]
    return coef[1] + 1j * coef[2]


def freq_key(f_hz):
    return float(f"{f_hz:.4g}")


def load_runs(folders):
    """Every burst in the samepin folders as a dict (state, f, t, p34, p35, path), in time order.

    t is the burst file's modification time, which is when it was saved: copy the folders with
    `cp -p` (or not at all), or the order is lost."""
    runs = []
    for folder in folders:
        m = STATE.search(os.path.basename(os.path.normpath(folder)))
        if not m:
            raise ValueError(f"{folder}: not a *_samepin_P1 or *_samepin_P2 folder")
        for path in sorted(glob.glob(os.path.join(folder, "*Hz_*.txt"))):
            b = BURST.match(os.path.basename(path))
            if not b:
                continue
            cap = reader.load_capture(path)
            p34, p35 = phasors(cap)
            runs.append(dict(state=m.group(1).upper(), f=freq_key(cap.meta.get("drive_freq_hz") or float(b.group(1))),
                             t=os.path.getmtime(path), p34=p34, p35=p35, path=path))
    return sorted(runs, key=lambda r: r["t"])


def same_pin_z(runs, rr, fe=None):
    """{f: {pin: array of R (ohm), one per P2 burst; 'se': {pin: standard error of their mean, the P1
    runs' own error included}; 'n1', 'n2'; 'bracketed'; 'p1_drift'}}.

    Amplitudes, not phasors, as docs/research/2026-12-02_adc_error.md §4 step 2 says: the origin of
    the phase labels moves from burst to burst (node A read -15.97 to -13.69° over the 65 captures
    of 2026-11-27, whatever the part), and a P1 phasor turned 2° against the P2 one moves |Z| by
    about +0.1 % (2026-12-10 review). On the resistor this test uses, V_A and V_B are in phase.

    Each P1 run (folder) counts as its mean amplitude at its mean time, so every burst of it counts,
    and the P1 level at a P2 burst is interpolated between the runs either side (one run: its mean).
    'bracketed' means P1 runs were taken both before and after the P2 bursts, so a drift that is
    linear in time cancels. 'p1_drift': {pin: last P1 run / first P1 run - 1}, None with one P1 run.
    It is the drive's drift across the test; much over 0.1 % and the A-B-A correction is doubtful."""
    fe = fe or reader.FrontEnd.case1()
    ga, gb = fe.gain_of("a"), fe.gain_of("b")
    by_f = defaultdict(list)
    for r in runs:
        by_f[r["f"]].append(r)
    out = {}
    for f, rs in sorted(by_f.items()):
        p1 = [r for r in rs if r["state"] == "P1"]
        p2 = [r for r in rs if r["state"] == "P2"]
        if not p1 or not p2:
            continue
        groups = defaultdict(list)                    # P1 bursts per folder (one run)
        for r in p1:
            groups[os.path.dirname(r["path"])].append(r)
        p1_runs = sorted(groups.values(), key=lambda g: np.mean([r["t"] for r in g]))
        t1 = np.array([np.mean([r["t"] for r in g]) for g in p1_runs])
        t2 = np.array([r["t"] for r in p2])
        row = dict(n1=len(p1), n2=len(p2), bracketed=bool(t1.min() < t2.min() and t1.max() > t2.max()), se={})
        row["p1_drift"] = None if len(p1_runs) < 2 else {
            pin: float(np.mean([abs(r[pin]) for r in p1_runs[-1]]) / np.mean([abs(r[pin]) for r in p1_runs[0]]) - 1)
            for pin, _ in PINS}
        # interpolation is linear in the values: the weight of run j at each P2 time is the interpolation of e_j
        w = np.column_stack([np.interp(t2, t1, e) for e in np.eye(len(p1_runs))])
        for pin, _ in PINS:
            amp1 = [np.array([abs(r[pin]) for r in g]) for g in p1_runs]
            m1 = np.array([a.mean() for a in amp1])
            se1 = np.array([a.std(ddof=1) / np.sqrt(len(a)) if len(a) > 1 else np.nan for a in amp1])
            a1 = w @ m1                               # the P1 level at each P2 burst
            a2 = np.array([abs(r[pin]) for r in p2])
            z = rr * ((gb / ga) * a1 / a2 - 1)
            row[pin] = z
            se2 = z.std(ddof=1) / np.sqrt(len(z)) if len(z) > 1 else np.nan
            dz = ((z + rr) / a1)[:, None] * w         # dZ_i / d(mean of P1 run j)
            row["se"][pin] = float(np.sqrt(se2 ** 2 + np.sum((dz.mean(axis=0) * se1) ** 2)))
        out[f] = row
    return out


def normal_z(folder, rr, zero_file):
    """{f: array of complex Z} from a normal-wiring `sweep <ohm>` folder, as freq_sweep.py computes it."""
    import autorange
    zero = reader.zero_cal(reader.load_capture(zero_file)) if zero_file and os.path.exists(zero_file) else None
    out = defaultdict(list)
    for path in sorted(glob.glob(os.path.join(folder, "*Hz_*.txt"))):
        with open(path) as fh:
            cap, _, z, _ = autorange.analyse(fh.read().splitlines(), rr, zero)
        out[freq_key(cap.meta.get("drive_freq_hz"))].append(z)
    return {f: np.array(v) for f, v in out.items()}


def _cell(z, ref, se=None):
    m = np.abs(z)
    if se is None:
        se = m.std(ddof=1) / np.sqrt(len(m)) if len(m) > 1 else float("nan")
    text = f"{m.mean():.1f} ± {se:.1f}"
    if ref:
        text += f" ({(m.mean() / ref - 1) * 100:+.2f} %)"
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folders", nargs="+", help="tools/sweep/<time>_samepin_P1 / _P2 folders")
    ap.add_argument("--ref", type=float, help="the resistor's meter value, ohm")
    ap.add_argument("--rr", type=float, default=1022.0, help="Rr in circuit, ohm (default 1022: the 1k position)")
    ap.add_argument("--normal", metavar="FOLDER", help="a normal-wiring `sweep <ohm>` folder of the same session")
    ap.add_argument("--zero", default=os.path.join(os.path.dirname(HERE), "tools", "zero_capture.txt"),
                    help="zero-cal for --normal (default: tools/zero_capture.txt)")
    args = ap.parse_args(argv)

    runs = load_runs(args.folders)
    seq = []                                   # the states of the folders, in the order they were taken
    for r in runs:
        folder = os.path.dirname(r["path"])
        if not seq or seq[-1][0] != folder:
            seq.append((folder, r["state"]))
    print(f"{len(runs)} bursts; order taken: " + " → ".join(state for _, state in seq))
    result = same_pin_z(runs, args.rr)
    normal = normal_z(args.normal, args.rr, args.zero) if args.normal else {}
    head = ["f (Hz)", "same pin, GPIO35", "same pin, GPIO34"] + (["normal wiring"] if normal else []) \
        + ["P1/P2 bursts", "P1 drift"]
    print("\n| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for f, row in result.items():
        cells = [f"{f:g}", _cell(row["p35"], args.ref, row["se"]["p35"]), _cell(row["p34"], args.ref, row["se"]["p34"])]
        if normal:
            cells.append(_cell(normal[f], args.ref) if f in normal else "-")
        cells.append(f"{row['n1']}/{row['n2']}" + ("" if row["bracketed"] else " (P1 not on both sides)"))
        cells.append("-" if row["p1_drift"] is None else f"{100 * row['p1_drift']['p35']:+.2f} %")
        print("| " + " | ".join(cells) + " |")
    print("\nP1 drift: the first P1 run against the last, on GPIO35 (the drive's drift during the test); "
          "much over 0.1 % and the correction for it is doubtful: take the runs again, closer together.")
    if any(not row["bracketed"] for row in result.values()):
        print("\nP1 bursts should come both before and after the P2 bursts (P1 → P2 → P1); without that, a drift of "
              "the drive between the runs adds about twice its size to Z.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
