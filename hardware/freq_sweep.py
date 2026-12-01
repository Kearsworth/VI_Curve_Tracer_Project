"""
freq_sweep.py — measure one DUT at every drive frequency case1_frontend_mf makes.

  python3 hardware/freq_sweep.py --ref 988            # a resistor: |Z| against its meter value
  python3 hardware/freq_sweep.py --short              # a jumper as DUT: channel B against channel A
  python3 hardware/freq_sweep.py --ref 988 --freqs 1000,333.3,90.9 --bursts 5

The method behind the sweep tables in docs/CASE1_WIRING.md (ADC step 3). At each frequency the
first burst is thrown away (the first one after a change), then --bursts bursts give the mean
and std of the lock-in Z. For a short, node A and node B are one point, so the ratio of their
drive-frequency phasors gives the gain and timing difference between the two channels.
Rr and the zero-cal come from tools/board_settings.json and tools/zero_capture.txt, as on the
board page. Every burst is saved under tools/sweep/<time>_<label>/ and the table is appended to
tools/board.log. On the board page: `sweep 988` or `sweep short`.
"""
import argparse
import datetime
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "vi_ml"))
import autorange  # noqa: E402
import reader     # noqa: E402
import synth      # noqa: E402

SWEEPS = os.path.join(autorange.TOOLS, "sweep")


def node_phasors(raw):
    """Drive-frequency phasors (volts) of node A and node B from a front-end raw dict."""
    vb = raw["i"] * raw["Rr"]
    va = raw["v"] + vb
    e = np.exp(-1j * raw["phase"])
    return 2 * np.mean(va * e), 2 * np.mean(vb * e)


def summarise(f_hz, raws, ref=None):
    """One table row (list of cells) for the bursts taken at f_hz."""
    z = np.array([autorange.lockin_z(r) for r in raws])
    mag, ang = np.abs(z), np.degrees(np.angle(z))
    sd = (lambda x: f" ± {np.std(x, ddof=1):.2g}") if len(z) > 1 else (lambda x: "")
    if ref is not None:
        return [f"{f_hz:.4g}", f"{mag.mean():.1f}{sd(mag)}", f"{(mag.mean() / ref - 1) * 100:+.2f} %",
                f"{ang.mean():+.2f}{sd(ang)}°"]
    ratio = np.array([b / a for a, b in (node_phasors(r) for r in raws)])
    gain = (np.abs(ratio) - 1) * 100
    # positive: channel B is sampled later than channel A, so its phasor looks ahead (the sign
    # of the 2026-11-27 short table in docs/CASE1_WIRING.md)
    t_us = np.angle(ratio) / (2 * np.pi * f_hz) * 1e6
    zm = z.mean()
    return [f"{f_hz:.4g}", f"{gain.mean():+.3f}{sd(gain)} %", f"{t_us.mean():+.2f}{sd(t_us)} µs",
            f"{zm.real:.1f} {'+' if zm.imag >= 0 else '-'} {abs(zm.imag):.1f}j"]


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(out + ["| " + " | ".join(r) + " |" for r in rows])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--ref", type=float, metavar="OHM", help="a resistor's meter value, ohm")
    what.add_argument("--short", action="store_true", help="a jumper as DUT (node A = node B)")
    ap.add_argument("--rr", type=float, help="Rr plugged in, ohm (default: tools/board_settings.json)")
    ap.add_argument("--freqs", help="comma-separated Hz (default: every frequency in synth.TEST_FREQS_HZ)")
    ap.add_argument("--bursts", type=int, default=3, help="bursts kept per frequency (default 3)")
    ap.add_argument("--label", help="name of the saved burst folder (default: R<ref> or short)")
    ap.add_argument("--zero", default=autorange.ZERO, metavar="FILE",
                    help="zero-cal capture taken with no DUT (default: tools/zero_capture.txt)")
    ap.add_argument("--port", default="auto")
    args = ap.parse_args(argv)

    rr = args.rr
    if rr is None:
        with open(autorange.SETTINGS) as fh:
            rr = float(json.load(fh)["rr"])
    zero = reader.zero_cal(reader.load_capture(args.zero)) if os.path.exists(args.zero) else None
    if zero is None:
        print(f"no zero-cal at {args.zero}: running without the offset correction")
        zero_note = "none"
    else:
        zero_note = (f"{os.path.basename(args.zero)} "
                     f"({datetime.datetime.fromtimestamp(os.path.getmtime(args.zero)):%Y-%m-%d %H:%M})")
    freqs = [float(x) for x in args.freqs.split(",")] if args.freqs else list(synth.TEST_FREQS_HZ)
    label = args.label or ("short" if args.short else f"R{args.ref:g}")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder = os.path.join(SWEEPS, f"{stamp}_{label}")
    os.makedirs(folder, exist_ok=True)

    port = args.port
    if port == "auto":
        from serial.tools import list_ports
        port = next((p.device for p in list_ports.comports() if p.vid in (0x10C4, 0x1A86, 0x0403, 0x303A)), None)
        if not port:
            sys.exit("board not found on USB")
    import serial

    print(f"sweep {label}: Rr {rr:g} ohm, zero-cal {zero_note}, "
          f"{len(freqs)} frequencies x (1 thrown away + {args.bursts}) bursts")
    rows = []
    with serial.Serial(port, reader.BAUD, timeout=0.2) as ser:
        reader.reset_board(ser)
        for f in freqs:
            m = int(min(1000, max(1, round(1000 / f))))
            hz, n = 1000 / m, autorange.cycles_for(1000 / m)
            autorange.capture(ser, hz, log=print)                   # first burst after the change: dropped
            raws = []
            for k in range(args.bursts):
                lines = autorange.read_burst(ser, hz, timeout=6 + (n + 6) / hz)
                with open(os.path.join(folder, f"{hz:.4g}Hz_{k + 1}.txt"), "w") as fh:
                    fh.write("\n".join(lines) + "\n")
                raws.append(autorange.analyse(lines, rr, zero)[1])
            rows.append(summarise(hz, raws, args.ref))
            print("    " + "  ".join(rows[-1]))
        reader.reset_board(ser)                                      # back to the firmware's defaults

    if args.short:
        header = ["f (Hz)", "gain B/A − 1", "time B − A", "Z left (Ω)"]
    else:
        header = ["f (Hz)", "|Z| (Ω)", f"vs meter {args.ref:g} Ω", "angle Z"]
    text = table(header, rows)
    print("\n" + text + f"\n\nbursts: {os.path.relpath(folder, ROOT)}")
    with open(autorange.LOG, "a") as fh:
        fh.write(f"== {stamp.replace('_', ' ')}  sweep  {label}  Rr {rr:g} ohm  zero {zero_note}\n"
                 f"{text}\nbursts: {os.path.relpath(folder, ROOT)}\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
