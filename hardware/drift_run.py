"""
drift_run.py — the long offset-drift test (docs/NEXT_BOARD_SESSION.md section 3): one 1 kHz burst
a minute for half an hour, with an LED (or a 1N4148) forward in the DUT slot at Rr 1k, or no DUT.

While the part is reverse-biased no current flows, so node B sits at exactly 0 V. After the
reader's offset correction (the zero-cal, plus the GPIO32 reference's move since it) node B should
read 0 there. Per burst it logs:
  - ref drift: the GPIO32 reference's move since the zero-cal, in counts (what the reader subtracts);
  - node B at rest, mV: the median over the samples with V_DUT < -0.5 V, with the correction and
    without it (the zero-cal's offsets alone);
  - the drive amplitude A, and the tester's answer on the part (autorange.judge, so REVIEW too).
Pass: node B at rest stays within +/-25 mV with the correction, and every burst is answered GOOD
(docs/NEXT_BOARD_SESSION.md: the part is a good LED or 1N4148). With no DUT pass --no-verify: an
open is answered FAULTY.
A burst that fails to read (a USB hiccup) or that dropped samples (the firmware's ovf / resyncs /
timeouts counters: its phase labels are off) is skipped and counted; more than 10 % skipped fails
the run, and three in a row stop it. If the very first burst fails, the setup is wrong and it stops.
It never waits for a key: a port that won't reopen is tried again after a few seconds.

    python3 hardware/drift_run.py                     # 30 bursts, one a minute (board page: drift 30)
    python3 hardware/drift_run.py --minutes 5         # after a power cycle
    python3 hardware/drift_run.py --file tools/drift/<time>/*.txt   # the table again, no board

The board is reset once at the start, then left running, as in a long session. Bursts are saved
under tools/drift/<time>/ and the table goes to tools/board.log.
"""
import argparse
import datetime
import json
import os
import sys
import time
import warnings
from dataclasses import replace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "vi_ml"))
import autorange  # noqa: E402
import reader     # noqa: E402

DRIFTS = os.path.join(autorange.TOOLS, "drift")
REST_V = -0.5          # V across the part below which a forward LED / diode carries no current
LIMIT_MV = 25.0        # pass band for node B at rest, the 2-minute check of 2026-11-27
MAX_SKIPPED = 0.10     # share of bursts that may fail to read before the run fails
SKIPS_IN_A_ROW = 3     # this many unreadable bursts in a row stop the run


def node_b_at_rest(raw):
    """Median node B voltage (V) over the samples where the part is reverse-biased."""
    rest = raw["v"] < REST_V
    if rest.sum() < 20:
        raise ValueError(f"only {rest.sum()} samples with V_DUT < {REST_V} V: is the part reversed, "
                         "or the drive off?")
    return float(np.median(raw["i"][rest] * raw["Rr"]))


def burst_stats(lines, rr, zero, verify=None):
    """One burst's row: ref drift (counts), node B at rest with and without the GPIO32
    correction (mV), A (V), and the verdict when `verify` (the vi_ml module) is given."""
    cap = reader.parse_capture(lines)
    info = {}
    raw = reader.frontend_to_raw(cap, Rr=rr, cal_a=zero[0], cal_b=zero[1], info=info)
    row = {"ref_drift": info.get("ref_drift_counts"), "rest_mv": 1000 * node_b_at_rest(raw),
           "rest_uncorrected_mv": None, "A": raw["A"], "verdict": "", "p_faulty": None}
    if row["ref_drift"] is not None:
        bare = reader.frontend_to_raw(replace(cap, ref_counts=None), Rr=rr,     # neither reading: uncorrected
                                      cal_a=replace(zero[0], ref_counts=None), cal_b=replace(zero[1], ref_counts=None))
        row["rest_uncorrected_mv"] = 1000 * node_b_at_rest(bare)
    if verify is not None:
        out = verify.verify(raw)
        row["verdict"], row["p_faulty"] = autorange.judge(raw, out)["verdict"], verify.p_faulty(out)
    return row


def fmt(t_s, row):
    drift = "-" if row["ref_drift"] is None else f"{row['ref_drift']:+.1f}"
    bare = "-" if row["rest_uncorrected_mv"] is None else f"{row['rest_uncorrected_mv']:+.1f}"
    flag = "" if abs(row["rest_mv"]) <= LIMIT_MV else "  OUT"
    verdict = f"{row['verdict']} {row['p_faulty']:.2f}" if row["verdict"] else ""
    return (f"{t_s / 60:6.1f} {drift:>9s} {row['rest_mv']:+12.1f} {bare:>14s} {row['A']:7.3f}  "
            f"{verdict}{flag}")


HEADER_LINE = "   min  ref (cnt)  node B rest mV  no GPIO32 mV  A (V)   verdict p_faulty"


def summary(rows, skipped=0):
    rest = np.array([r["rest_mv"] for r in rows])
    text = (f"{len(rows)} bursts{f' ({skipped} skipped)' if skipped else ''}: node B at rest "
            f"{rest.min():+.1f} .. {rest.max():+.1f} mV with the correction (pass band +/-{LIMIT_MV:g})")
    bare = [r["rest_uncorrected_mv"] for r in rows if r["rest_uncorrected_mv"] is not None]
    if bare:
        text += f", {min(bare):+.1f} .. {max(bare):+.1f} mV without it"
    verdicts = sorted({r["verdict"] for r in rows if r["verdict"]})
    if verdicts:
        text += f"; verdicts: {', '.join(verdicts)}"
    # GOOD on every burst, not just the same answer (2026-12-10 review: an all-FAULTY run passed)
    ok = np.all(np.abs(rest) <= LIMIT_MV) and set(verdicts) <= {"GOOD"} and skipped <= MAX_SKIPPED * (len(rows) + skipped)
    return text + ("  -> PASS" if ok else "  -> FAIL"), bool(ok)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--minutes", type=int, default=30, help="bursts to take, one per --every s (default 30)")
    ap.add_argument("--every", type=float, default=60.0, help="seconds between bursts (default 60)")
    ap.add_argument("--rr", type=float, help="Rr plugged in, ohm (default: tools/board_settings.json)")
    ap.add_argument("--zero", default=autorange.ZERO, metavar="FILE",
                    help="zero-cal capture taken with no DUT (default: tools/zero_capture.txt)")
    ap.add_argument("--port", default="auto")
    ap.add_argument("--file", nargs="+", metavar="BURST", help="saved bursts to tabulate instead of the board")
    ap.add_argument("--no-verify", action="store_true")
    args = ap.parse_args(argv)

    rr = args.rr
    if rr is None:
        with open(autorange.SETTINGS) as fh:
            rr = float(json.load(fh)["rr"])
    if not os.path.exists(args.zero):
        sys.exit(f"zero-cal not found: {args.zero} (take one with no DUT: Enter, then `zero`)")
    zero = reader.zero_cal(reader.load_capture(args.zero))
    if zero[0].ref_counts is None:
        sys.exit(f"{args.zero} has no GPIO32 reading: take the zero-cal with case1_frontend_mf")
    verify = None
    if not args.no_verify:
        warnings.filterwarnings("ignore", category=UserWarning)
        import verify

    rows = []
    if args.file:
        print(HEADER_LINE)
        t0 = min(os.path.getmtime(p) for p in args.file)
        for path in sorted(args.file, key=os.path.getmtime):
            with open(path) as fh:
                rows.append(burst_stats(fh.read().splitlines(), rr, zero, verify))
            print(fmt(os.path.getmtime(path) - t0, rows[-1]))
        print(summary(rows)[0])
        return 0

    port = args.port
    if port == "auto":
        from serial.tools import list_ports
        port = next((p.device for p in list_ports.comports() if p.vid in (0x10C4, 0x1A86, 0x0403, 0x303A)), None)
        if not port:
            sys.exit("board not found on USB")
    import serial

    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder = os.path.join(DRIFTS, stamp)
    os.makedirs(folder, exist_ok=True)
    print(f"drift run: {args.minutes} bursts every {args.every:g} s, Rr {rr:g} ohm, zero-cal "
          f"{os.path.basename(args.zero)} (ref {zero[0].ref_counts:.1f} counts); Ctrl+C stops early")
    print(HEADER_LINE)
    out_lines, skipped, in_a_row = [], 0, 0
    with serial.Serial(port, reader.BAUD, timeout=0.2) as ser:
        reader.reset_board(ser)
        autorange.capture(ser, 1000.0, log=lambda m: None)     # set 1 kHz; this first burst is dropped
        t0 = time.monotonic()
        try:
            for k in range(args.minutes):
                try:
                    if k:
                        # closed while it waits: left open and unread, macOS stops passing data on (autorange)
                        ser.close()
                        time.sleep(max(0.0, t0 + k * args.every - time.monotonic()))
                        autorange.reopen(ser, ask=lambda msg: time.sleep(3))    # unattended: no Enter
                    ser.reset_input_buffer()
                    autorange.read_burst(ser, 1000.0, timeout=10)  # dropped: a reopened port can start with junk
                    lines = autorange.read_burst(ser, 1000.0, timeout=10)
                    flags = autorange.burst_flags(lines)
                    if flags:
                        raise ValueError("dropped samples (" + ", ".join(f"{k_}={v:g}" for k_, v in flags.items()) + ")")
                    with open(os.path.join(folder, f"burst_{k + 1:03d}.txt"), "w") as fh:
                        fh.write("\n".join(lines) + "\n")
                    rows.append(burst_stats(lines, rr, zero, verify))
                    out_lines.append(fmt(time.monotonic() - t0, rows[-1]))
                    in_a_row = 0
                except Exception as e:                  # a USB hiccup or a garbled burst; Ctrl+C still stops
                    if not rows:
                        sys.exit(f"the first burst failed, check the setup (LED forward in the DUT slot, "
                                 f"case1_frontend_mf running): {e}")
                    skipped, in_a_row = skipped + 1, in_a_row + 1
                    out_lines.append(f"{(time.monotonic() - t0) / 60:6.1f}  burst {k + 1} skipped: {e}")
                    if in_a_row >= SKIPS_IN_A_ROW:
                        print(out_lines[-1], flush=True)
                        out_lines.append(f"[{in_a_row} bursts in a row failed: stopped]")
                print(out_lines[-1], flush=True)
                if in_a_row >= SKIPS_IN_A_ROW:
                    break
        except KeyboardInterrupt:
            print("\n[stopped]")
    if not rows:
        return 1
    text, ok = summary(rows, skipped)
    print(text + f"\nbursts: {os.path.relpath(folder, ROOT)}")
    with open(autorange.LOG, "a") as fh:
        fh.write(f"== {stamp.replace('_', ' ')}  drift  Rr {rr:g} ohm  zero {os.path.basename(args.zero)}\n"
                 + "\n".join([HEADER_LINE] + out_lines) + f"\n{text}\nbursts: {os.path.relpath(folder, ROOT)}\n\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
