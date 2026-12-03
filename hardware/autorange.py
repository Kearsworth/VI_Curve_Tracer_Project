"""
autorange.py — measure a part at the drive frequency and Rr that make its V-I loop readable.

A loop is readable when the part's impedance |Z| is near the sense resistor Rr. One frequency
can't do that for every capacitor (0.1 uF wants 1 kHz with Rr 1k, 1000 uF wants 1 Hz with
220 ohm), so — like a commercial tracer — this picks the condition per part, with the same
rule synth trains on: synth.auto_range over synth.TEST_FREQS_HZ x synth.RR_OPTIONS.

  python3 hardware/autorange.py                  # Rr connected now: tools/board_settings.json
  python3 hardware/autorange.py --rr 1022 --rr-values 217.6,1022,10290,101300
  python3 hardware/autorange.py --rr 1022 --zero hardware/captures/2026-11-27_mf1k_zero_ref_noDUT.txt

Needs firmware case1_frontend_mf (selectable frequency). Steps:
  1. reset the board, take one 1 kHz burst with the Rr connected now
  2. lock-in Z at 1 kHz. A nonlinear part (diode/LED/Zener: strong harmonics, well above the
     noise's) stays at 1 kHz with Rr 1k, where synth trains semiconductors
  3. a linear part: model Z(f) from that one value (R, or R + C / R + L in series) and pick
     (f, Rr)
  4. if that needs another Rr: asks you to move the Rr selector jumper, then waits for Enter
  5. if it still looks like a short at the smallest Rr: one look at 1 Hz — a big C opens up
     there, a real short doesn't
  6. capture at the chosen condition, run verify, print verdict and value; the capture goes to
     tools/last_capture.txt and the summary to tools/board.log, like the board page
"""
import argparse
import datetime
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "vi_ml"))
import reader  # noqa: E402
import synth   # noqa: E402
import verify  # noqa: E402  (REVIEW_BAND only; the models load on the first verify() call)

TOOLS = os.path.join(ROOT, "tools")
SETTINGS = os.path.join(TOOLS, "board_settings.json")
ZERO = os.path.join(TOOLS, "zero_capture.txt")
LAST = os.path.join(TOOLS, "last_capture.txt")
LOG = os.path.join(TOOLS, "board.log")
DEFAULT_RR_VALUES = (217.6, 1022.0, 10290.0, 101300.0)   # measured on the board, same order as RR_OPTIONS
NONLINEAR_THD = 0.15        # harmonics / fundamental of the current: diode ~0.5, R/C/L < 0.05
# ...and the harmonics must stand this far above what the noise alone gives (noise_thd). Noise
# alone reads 1.4-1.9x noise_thd (no-DUT captures with a small sine added); real diodes/LEDs
# 41-118x, synth D/LED/Zener 22x and up. 2026-12-01: a good 100 kohm at Rr 1k (|Z|/Rr ~95) read
# harmonics 0.21-0.24 from noise, was called nonlinear and auto-range never moved Rr.
NOISE_THD_FACTOR = 3.0
SHORT_RATIO = synth.SHORT_RATIO   # |Z| / Rr below this at the smallest Rr: short, or a C too big for 1 kHz
HEADER = "index,t_us,phase_rad,adc_v_counts,adc_i_counts"

# Where the model's verdict applies (judge). synth.auto_range puts |Z|/Rr in [0.5, 2] when it
# can; values between two Rr decades or at the ends of synth.VALUE_RANGE land at ~0.28-3.2.
# Outside RATIO_LO..RATIO_HI the model has never seen the shape. Measured 2026-11-27: a good
# 10 ohm at Rr 221 (0.05) looks like a short, a good 1 Mohm at Rr 101k (9.8) like an open.
# Both read right as values, so the tester answers OUT_OF_RANGE with the value.
RATIO_LO, RATIO_HI = 0.25, 4.0
SHORT_OHM, SHORT_OF_RR = 5.0, 0.01   # a short reads ~1-4 ohm (wire, contacts, 0.25 % channel gain x Rr)
MIN_SNR = 8.0                        # the current's fundamental vs its noise; an open reads ~1.5


# ---------------------------------------------------------------- analysis (no hardware)
def lockin_z(raw):
    e = np.exp(-1j * raw["phase"])
    return complex(np.mean(raw["v"] * e) / np.mean(raw["i"] * e))


def current_thd(raw):
    """Harmonic content of the DUT current (2nd..5th over the fundamental), from the
    phase-binned signature, so it works at any samples-per-cycle."""
    import calibrate
    i = calibrate.calibrate(raw)[:, 1]
    h = np.abs(np.fft.rfft(i - i.mean()))
    return float(np.sqrt(np.sum(h[2:6] ** 2)) / (h[1] + 1e-12))


def noise_thd(raw):
    """The current_thd that noise alone would give: noise per harmonic bin (lock-in on the
    samples left after the fundamental and harmonics 2-5 are fitted out), four bins, over the
    fundamental."""
    i, ph = raw["i"], raw["phase"]
    X = np.column_stack([np.ones_like(ph)] + [g(k * ph) for k in range(1, 6) for g in (np.cos, np.sin)])
    coef, *_ = np.linalg.lstsq(X, i, rcond=None)
    per_bin = np.std(i - X @ coef) * np.sqrt(2 / len(i))
    return float(2 * per_bin / (np.hypot(coef[1], coef[2]) + 1e-30))


def is_nonlinear(raw):
    """Diode / LED / Zener: strong harmonics in the current, well above the noise's."""
    thd = current_thd(raw)
    return thd > NONLINEAR_THD and thd > NOISE_THD_FACTOR * noise_thd(raw)


def current_snr(raw):
    """Drive-frequency current amplitude over its noise (lock-in): ~1.5 for an open socket,
    90+ for a 1 Mohm resistor at Rr 101k, hundreds for parts in range (2026-11-27)."""
    i, ph = raw["i"], raw["phase"]
    i1 = 2 * np.mean(i * np.exp(-1j * ph))
    resid = i - i.mean() - np.real(i1 * np.exp(1j * ph))
    return float(abs(i1) / (np.std(resid) * np.sqrt(2 / len(i)) + 1e-30))


def judge(raw, ml):
    """
    The tester's final answer for one capture: the model's verdict where it applies, otherwise
    an answer from the lock-in value. `ml` is verify.verify(raw). Returns a dict with:
      verdict  GOOD / FAULTY / OUT_OF_RANGE / REVIEW
      range    ok / open / short / below / above / nonlinear
      reason   one line for a person
      z_ohm, ratio (|Z|/Rr), snr
    - no current above the noise: open (FAULTY)
    - nonlinear part (diode, LED, Zener; is_nonlinear): the model's verdict. They are measured at the
      training condition, so there's no range question.
    - |Z| under max(5 ohm, 1 % of Rr): short (FAULTY)
    - |Z|/Rr outside RATIO_LO..RATIO_HI: OUT_OF_RANGE with the value. The model can't judge
      that shape at this Rr / frequency.
    - otherwise: the model's verdict
    Wherever the model's verdict would be the answer, a p_faulty inside verify.REVIEW_BAND
    gives REVIEW instead. OUT_OF_RANGE is about the measurement (another Rr or frequency
    would fix it); REVIEW is about the part (its shape sits between good and faulty, so a
    person checks it, e.g. against a known-good part).
    """
    rr = float(raw["Rr"])
    z = lockin_z(raw)
    ratio, snr = abs(z) / rr, current_snr(raw)
    base = {"z_ohm": float(abs(z)), "ratio": float(ratio), "snr": snr, "ml": ml}

    def model(rng, reason):
        if verify.in_review_band(ml):
            lo, hi = verify.REVIEW_BAND
            return {**base, "verdict": "REVIEW", "range": rng,
                    "reason": f"model unsure (p_faulty {verify.p_faulty(ml):.2f}, review band {lo}-{hi}, "
                              f"leans {ml['verdict']}): check this part by hand"}
        return {**base, "verdict": ml["verdict"], "range": rng, "reason": reason}

    if snr < MIN_SNR:
        return {**base, "verdict": "FAULTY", "range": "open", "reason": "no measurable current: open"}
    if is_nonlinear(raw):
        return model("nonlinear", "nonlinear part: model verdict")
    if abs(z) < max(SHORT_OHM, SHORT_OF_RR * rr):
        return {**base, "verdict": "FAULTY", "range": "short", "reason": f"|Z| {abs(z):.1f} ohm: short"}
    if ratio < RATIO_LO or ratio > RATIO_HI:
        side = "below" if ratio < RATIO_LO else "above"
        # reactive only if X stands clear of the ~1 % of Rr error floor (channel gain/timing): a
        # 10 ohm resistor at Rr 221 shows ~1 ohm of fake X, which is 10 % of its |Z|
        reactive = abs(z.imag) > 0.1 * abs(z) and abs(z.imag) > 0.02 * rr
        at_limit = (rr <= 1.05 * min(DEFAULT_RR_VALUES)) if side == "below" else (rr >= 0.95 * max(DEFAULT_RR_VALUES))
        if reactive:
            hint = "another drive frequency (run auto-range)"
        elif at_limit:
            hint = "nothing this board has: outside its range for resistive parts"
        else:
            hint = "a smaller Rr" if side == "below" else "a larger Rr"
        return {**base, "verdict": "OUT_OF_RANGE", "range": side,
                "reason": f"|Z| {fmt_ohm(abs(z))} is {side} what Rr {fmt_ohm(rr)} can judge "
                          f"(|Z|/Rr {ratio:.2f}, judged {RATIO_LO}-{RATIO_HI}); needs {hint}"}
    return model("ok", "in range: model verdict")


def fmt_ohm(r):
    return f"{r / 1e6:.3g} Mohm" if r >= 1e6 else f"{r / 1e3:.3g} kohm" if r >= 1e3 else f"{r:.3g} ohm"


# |Z| at any frequency from one reading; lives in synth so the training data ranges parts the same
# way (synth.tester_range runs the whole ranging flow for both)
z_model = synth.z_model


def plan(z, f, nonlinear):
    """(drive Hz, nominal Rr) for a part measured as z at f."""
    if nonlinear:
        return synth.DEFAULT_F, synth.DEFAULT_RR
    return synth.auto_range(z_model(z, f))


def describe(z, f, rr=None):
    """R, C + R or L + R from the lock-in Z. With rr, reactance under 2 % of Rr counts as the
    ~1 % channel error floor, not a C or L (judge uses the same floor): a 10 ohm resistor at
    Rr 221 shows ~1.4 ohm of fake X, which is 13 % of its |Z|."""
    w = 2 * np.pi * f
    if abs(z.imag) < 0.1 * abs(z) or (rr is not None and abs(z.imag) < 0.02 * rr):
        return f"R = {abs(z):.1f} ohm"
    if z.imag < 0:
        return f"C = {-1 / (w * z.imag) * 1e9:.4g} nF + {z.real:.0f} ohm (series)"
    return f"L = {z.imag / w * 1e3:.4g} mH + {z.real:.0f} ohm (series)"


def cycles_for(hz):
    """Whole cycles per burst: ~3 s of signal, 4..32 cycles."""
    return int(min(32, max(4, round(3 * hz))))


# ---------------------------------------------------------------- board I/O
def read_burst(ser, hz, timeout, command=None):
    """Lines of the first whole burst whose meta line says drive_freq_hz ~ hz.

    With `command`: send it, and take only a burst that starts after the board has answered
    `# ok cmd='...'` for every one of its lines, so the burst was captured after the command and
    not before it (with the old Rr, or bytes the PC still held: on 2026-12-02 a reopened port
    first gave ~24 kB of zeros and junk). It goes again each second until all lines are answered:
    a board that was just reset misses them while booting, or drops the first line. A `# error`
    before that counts only if it quotes our own line: the leading newline of the command flushes
    whatever junk sat in the board's line buffer, and the board says `# error` about that junk."""
    buf, lines, active, t_end = b"", [], False, time.monotonic() + timeout
    want = {c.strip() for c in (command or "").splitlines() if c.strip()}
    seen, t_sent, t_rx = set(), -1e9, -1e9
    acked = not want
    while time.monotonic() < t_end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            buf += chunk
            t_rx = time.monotonic()
        *done, buf = buf.split(b"\n")
        for raw in done:
            line = raw.decode("ascii", "replace").rstrip("\r")
            if not acked:
                k = max(line.find("# ok cmd="), line.find("# error"))
                line = line[k:] if k > 0 else line          # junk (NULs) glued in front of the answer
                quoted = line.split("'")[1].strip() if line.count("'") >= 2 else None
                if line.startswith("# ok cmd=") and quoted in want:
                    seen.add(quoted)
                    acked = seen == want
                elif line.startswith("# error") and quoted in want:
                    raise RuntimeError(line)
                continue
            if line.startswith("# error"):
                raise RuntimeError(line)
            if line.startswith("# drive_freq_hz="):
                f = float(line.split()[1].split("=")[1])
                active = abs(f - hz) / hz < 0.02
                lines = [line, HEADER] if active else []
                continue
            if active:
                lines.append(line)
                if line.startswith("# burst="):
                    return lines
        # resend only when the line is quiet: bytes in the last 50 ms may be an `# ok` on its way
        # (921600 baud: a whole answer takes < 1 ms); a junk-filled buffer with no newline is not
        now = time.monotonic()
        if not acked and now - t_sent > 1.0 and now - t_rx > 0.05:
            ser.write(command.encode())
            t_sent = time.monotonic()
    raise TimeoutError(f"no {hz:g} Hz burst within {timeout:.0f} s: is case1_frontend_mf running?")


def capture(ser, hz, log=print):
    m = int(min(1000, max(1, round(1000 / hz))))
    hz = 1000 / m
    n = cycles_for(hz)
    log(f"  capture {hz:.4g} Hz, {n} cycles ...")
    ser.reset_input_buffer()
    # The board reads commands only between bursts: after a slow capture (4 cycles at 1 Hz) it
    # keeps sending bursts that long, so the next command can wait a whole one first.
    busy = getattr(ser, "_tester_burst_s", 0.0)
    lines = read_burst(ser, hz, timeout=8 + busy + (n + 6) / hz, command=f"\nf {hz:.6g}\nn {n}\n")
    try:
        ser._tester_burst_s = (n + 2) / hz
    except AttributeError:
        pass
    return lines


def reopen(ser, tries=3):
    """Open the port again after the owner moved the Rr jumper; a USB hiccup gets another Enter."""
    import serial
    for k in range(tries):
        try:
            ser.open()
            return
        except serial.SerialException as e:
            if k == tries - 1:
                raise
            input(f"    >> เปิดพอร์ตไม่ได้ ({e}): เช็คสาย USB แล้วกด Enter อีกครั้ง ")


def analyse(lines, rr, zero):
    cap = reader.parse_capture(lines)
    kw = dict(cal_a=zero[0], cal_b=zero[1]) if zero else {}
    raw = reader.frontend_to_raw(cap, Rr=rr, **kw)
    return cap, raw, lockin_z(raw), current_thd(raw)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", default="auto")
    ap.add_argument("--rr", type=float, help="Rr connected now, ohm (default: tools/board_settings.json)")
    ap.add_argument("--rr-values", default=",".join(f"{v:g}" for v in DEFAULT_RR_VALUES),
                    help="actual values of the 220/1k/10k/100k positions, ohm")
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--zero", default=ZERO, metavar="FILE",
                    help="zero-cal capture taken with no DUT (default: tools/zero_capture.txt)")
    args = ap.parse_args(argv)

    settings = {}
    if os.path.exists(SETTINGS):
        with open(SETTINGS) as fh:
            settings = json.load(fh)
    rr_values = [float(x) for x in args.rr_values.split(",")]
    actual = dict(zip(synth.RR_OPTIONS, rr_values))
    rr_now = args.rr or float(settings.get("rr", 1022.0))
    if args.zero != ZERO and not os.path.exists(args.zero):
        sys.exit(f"zero-cal file not found: {args.zero}")
    zero = reader.zero_cal(reader.load_capture(args.zero)) if os.path.exists(args.zero) else None
    if zero is None:
        print("no zero-cal capture: running without the offset correction (pass --zero FILE)")
    port = args.port
    if port == "auto":
        from serial.tools import list_ports
        port = next((p.device for p in list_ports.comports() if p.vid in (0x10C4, 0x1A86, 0x0403, 0x303A)), None)
        if not port:
            sys.exit("board not found on USB")

    import serial
    with serial.Serial(port, reader.BAUD, timeout=0.2) as ser:
        reader.reset_board(ser)
        print(f"[1] 1 kHz with Rr {rr_now:g} ohm")
        lines = capture(ser, 1000.0)
        cap, raw, z, thd = analyse(lines, rr_now, zero)
        nonlinear = is_nonlinear(raw)
        noisy = "" if nonlinear or thd <= NONLINEAR_THD else f" (noise alone gives ~{noise_thd(raw):.2f}: not a diode)"
        print(f"    |Z| {abs(z):.4g} ohm, angle {np.degrees(np.angle(z)):+.1f} deg, harmonics {thd:.2f}{noisy}"
              f" -> {'nonlinear (diode/LED/Zener)' if nonlinear else describe(z, 1000.0, rr_now)}")

        def need_rr(nominal):
            nonlocal rr_now
            want = actual[nominal]
            if abs(want - rr_now) / want > 0.05:
                # Closed while you move the jumper. Left open and unread, it fills up and macOS stopped
                # passing data on: 2026-12-02, no burst within 6 s after Enter while the board kept
                # sending (its burst count ran on unbroken). Opening it again doesn't reset the board.
                ser.close()
                input(f"    >> ย้ายสายเลือก Rr ไปที่ตัว {want:g} ohm แล้วกด Enter (ตอนนี้ {rr_now:g} ohm) ")
                reopen(ser)
                rr_now = want

        if nonlinear:
            f_hz, rr_nom = plan(z, 1000.0, nonlinear)
            print(f"[2] plan: {f_hz:.4g} Hz with Rr {actual[rr_nom]:g} ohm")
            need_rr(rr_nom)
            lines = capture(ser, f_hz)
            cap, raw, z, thd = analyse(lines, rr_now, zero)
        else:
            # R, C, L: the ranging flow synth trains on (synth.tester_range): plan from the 1 kHz
            # reading, check 1 Hz if it looks like a short, and re-plan from a reading that landed
            # outside |Z|/Rr 0.5-2 (a big C read at Rr 1k gives a few % of signal: its angle, and
            # so the plan, can be far off)
            start = min(actual, key=lambda k: abs(actual[k] - rr_now))
            seen = {(1000.0, start): (lines, cap, raw, z, thd)}

            def measure(f, nominal):
                if (f, nominal) not in seen:
                    need_rr(nominal)
                    got = capture(ser, f)
                    seen[(f, nominal)] = (got,) + tuple(analyse(got, rr_now, zero))
                    zz = seen[(f, nominal)][3]
                    print(f"    {f:.4g} Hz, Rr {rr_now:g} ohm: |Z| {abs(zz):.4g} ohm, {describe(zz, f, rr_now)}")
                return seen[(f, nominal)][3]

            f_hz, rr_nom = synth.tester_range(measure, rr_start=start, log=lambda m: print(f"[2] {m}"))
            lines, cap, raw, z, thd = seen[(f_hz, rr_nom)]
            if abs(actual[rr_nom] - rr_now) / actual[rr_nom] > 0.05:      # last reading elsewhere: go back
                need_rr(rr_nom)
                lines = capture(ser, f_hz)
                cap, raw, z, thd = analyse(lines, rr_now, zero)

    with open(LAST, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    kind = "nonlinear (diode/LED/Zener)" if nonlinear else describe(z, f_hz, rr_now)   # an R/C/L value means nothing for a diode
    result = f"{f_hz:.4g} Hz, Rr {rr_now:g} ohm: |Z| {abs(z):.4g} ohm, {kind}, |Z|/Rr {abs(z) / rr_now:.2f}"
    print(f"[4] {result}")
    verdict = ""
    if not args.no_verify:
        import warnings
        warnings.filterwarnings("ignore", category=UserWarning)
        import verify
        ml = verify.verify(raw)
        final = judge(raw, ml)
        verdict = f"{ml}\n=> {final['verdict']} ({final['range']}): {final['reason']}"
        print(f"    {ml}")
        print(f"    => {final['verdict']} ({final['range']}): {final['reason']}")
    if settings:
        settings["rr"] = rr_now
        with open(SETTINGS, "w") as fh:
            json.dump(settings, fh)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG, "a") as fh:
        fh.write(f"== {stamp}  autorange  {result}\n{verdict}\n\n")
    if abs(rr_now - actual[synth.DEFAULT_RR]) > 1:
        print(f"    (สายเลือก Rr อยู่ที่ {rr_now:g} ohm — ย้ายกลับ 1k ก่อนวัดไดโอด/LED ในช่อง board)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
