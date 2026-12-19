"""
reader.py — turn the ESP32's serial stream into the pipeline's raw dict.

    serial lines  ->  parse_capture  ->  capture_to_raw  ->  {v, i, phase, A, Rr}
                                                              -> calibrate.calibrate(...)

Frame format: docs/DATA_CONTRACT.md section 7 (firmware/esp32/loopback/sine_capture):

    # key=value key=value ...          <- capture settings, once at boot
    index,t_us,phase_rad,adc_v_counts,adc_i_counts

Nothing here touches the ML code: the dict returned matches DATA_CONTRACT.md section 1, and
the phase comes straight from the firmware's `phase_rad` column (drive phase, not geometry).

Usage (from repo root):
    python3 hardware/reader.py --port /dev/cu.usbserial-XXXX --loopback --verify
    python3 hardware/reader.py --file capture.csv --loopback
    python3 hardware/reader.py --port /dev/cu.usbserial-XXXX --frontend --rr 1000 --verify
        (standalone front end, docs/STANDALONE_TESTER_PLAN.md: adc_v = node A, adc_i = node B)
        The front-end constants are picked from the meta line: `frontend_case=1` (Case 1 board,
        docs/CASE1_WIRING.md) -> FrontEnd.case1(); no key -> FrontEnd() (Stage 1, +-5 V).
        Override with --fe stage1|case1.
"""
import argparse
import inspect
import os
import sys
import time
from dataclasses import dataclass, field, replace

import numpy as np

BAUD = 921600
ADC_MAX = 4095            # 12-bit
ADC_VREF_DEFAULT = 3.3


# ----------------------------------------------------------------------------------------
# counts -> volts
# ----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ChannelCal:
    """Per-channel linear correction: volts = (counts - offset_counts) * volts_per_count.
    ref_counts: the reference-divider reading taken with the zero capture (case1_frontend_mf
    reads GPIO32 after every burst); frontend_to_raw shifts the offset by how far the
    reference has moved since. None = no reference (older firmware): offsets used as they are."""
    offset_counts: float
    volts_per_count: float
    ref_counts: float = None

    def to_volts(self, counts):
        return (np.asarray(counts, float) - self.offset_counts) * self.volts_per_count

    @classmethod
    def ideal(cls, vref=ADC_VREF_DEFAULT):
        """Textbook ADC, signal biased at mid-rail. Known to be WRONG on this ESP32
        (Stage 2 measured adc ~ 16*dac - 231, i.e. a real offset) — fine as a fallback."""
        return cls(ADC_MAX / 2, vref / ADC_MAX)

    @classmethod
    def centered_on(cls, counts, vref=ADC_VREF_DEFAULT):
        """LOOPBACK ONLY: assume a symmetric sine and put zero volts at its centre.
        Uses the midpoint of the 2nd/98th percentiles (unbiased for a sine, robust to
        spikes). Wrong for a real DUT — a diode's V/I is not symmetric about the bias."""
        lo, hi = np.percentile(np.asarray(counts, float), [2, 98])
        return cls((lo + hi) / 2, vref / ADC_MAX)

    @classmethod
    def zeroed(cls, counts, pin_volts, vref=ADC_VREF_DEFAULT):
        """Offset-only fit: the mean of `counts` reads as `pin_volts` (ideal slope kept).
        Built by `zero_cal` from a no-DUT capture, where both nodes are known to sit at 0 V."""
        vpc = vref / ADC_MAX
        return cls(float(np.mean(counts)) - pin_volts / vpc, vpc)


# ----------------------------------------------------------------------------------------
# parsing
# ----------------------------------------------------------------------------------------
@dataclass
class Capture:
    meta: dict = field(default_factory=dict)      # numeric `# key=value` settings
    index: np.ndarray = None
    t_us: np.ndarray = None
    phase: np.ndarray = None
    adc_v: np.ndarray = None
    adc_i: np.ndarray = None
    n_bad_lines: int = 0                          # malformed data lines that were skipped
    n_dup_lines: int = 0                          # repeated/stale rows dropped (see parse_capture)
    ref_counts: float = None                      # mean `ref_counts=` of the `# burst=` lines (reference divider)


_TEXT_META = ("vi_align",)          # meta values kept as text; the rest are numbers


def _parse_meta(line, meta):
    for tok in line.lstrip("#").split():
        key, sep, val = tok.partition("=")
        if sep:
            try:
                meta[key] = float(val)
            except ValueError:
                if key in _TEXT_META:
                    meta[key] = val


def trapezoid_gain(meta):
    """What the firmware's V/I alignment does to node A's fundamental. With vi_align=trapezoid
    (case1_frontend_mf) it reads A at B's instant as the mean of the two A conversions one ADC
    slot (adc_us_per_conv) either side, which scales a sine by cos(2*pi*f*dt); averaging M pairs
    acts on both channels alike. 2026-12-02 (Codex, on the 1 nF sweep): that predicts |Z| of the
    988 ohm resistor -0.401 % low at 1 kHz against -0.431 % measured; undone it reads 987.7 ohm.
    It explains only -0.045 % of the -0.70 % at 333 Hz.
    case1_frontend_1k's vi_align=interp also averages the A conversions either side of B, so in
    theory it loses the same 0.4 % (2026-12-09 review). It is left out: that firmware's own 988 ohm
    capture (100 pF era) reads 988.8 ohm without it, and would read ~992.8 with it; what offsets it
    there was never separated, and the sketch is a fallback, not in use."""
    f, dt = meta.get("drive_freq_hz"), meta.get("adc_us_per_conv")
    if meta.get("vi_align") != "trapezoid" or not f or not dt:
        return 1.0
    return float(np.cos(2 * np.pi * f * dt * 1e-6))


def _parse_row(line):
    """Return (index, t_us, phase, v, i) or None if the line isn't a valid data row."""
    parts = line.split(",")
    if len(parts) != 5:
        return None
    try:
        idx, t_us, phase, v, i = int(parts[0]), int(parts[1]), float(parts[2]), int(parts[3]), int(parts[4])
    except ValueError:
        return None
    if not (0 <= v <= ADC_MAX and 0 <= i <= ADC_MAX and 0.0 <= phase <= 2 * np.pi + 1e-3):
        return None
    return idx, t_us, phase, v, i


def _rows_freq(rows):
    """The drive frequency (Hz) parsed rows show by themselves: the phase label's advance over t_us
    between neighbouring rows, median over the pairs (a lost row or a wrap doesn't move it).
    None with too few rows."""
    if len(rows) < 3:
        return None
    a = np.array(rows, float)
    dt, dph = np.diff(a[:, 1]) * 1e-6, np.mod(np.diff(a[:, 2]), 2 * np.pi)
    ok = (dt > 0) & (dph > 0)
    if ok.sum() < 2:
        return None
    return float(np.median(dph[ok] / dt[ok]) / (2 * np.pi))


def parse_capture(lines, max_cycles=None):
    """
    Parse serial lines into a Capture. Comment lines (#) feed `meta`; the CSV header and any
    malformed line (e.g. a half-received first line after opening the port) are skipped and
    counted in `n_bad_lines`. If `max_cycles` is set, stop reading as soon as that many
    FULL drive cycles have been seen (a cycle = one wrap of phase_rad back to ~0).

    Rows whose index is not ahead of the previous row's are dropped (`n_dup_lines`): when the
    PC reads too slowly the CP2102's buffer overflows and old 64-byte USB packets come through
    again (seen 2026-11-27). Lost rows (index jumps forward) are kept. A meta or header line,
    or 50 "stale" rows in a row, starts a new stream (the board was reset): the index check starts
    over, and the rows of every stream are kept, phase-labelled, with `meta` from the last one.
    That is fine for repeats of one setting (12 saved captures hold two streams at 1 kHz) and
    wrong for bursts at different settings, so streams at different drive frequencies are refused.
    """
    cap = Capture()
    rows, wraps, last_phase = [], 0, None
    last_idx, stale_run = None, 0
    refs, stopped_early = [], False
    it = iter(lines)
    for line in it:
        if isinstance(line, bytes):
            line = line.decode("ascii", errors="replace")
        line = line.strip()
        if not line or line.startswith("index"):
            last_idx = None
            continue
        if line.startswith("#"):
            if "drive_freq_hz=" in line:
                last_idx = None
                before = cap.meta.get("drive_freq_hz")
                _parse_meta(line, cap.meta)
                now = cap.meta.get("drive_freq_hz")
                if rows and not before and now:
                    # rows from a stream opened mid-burst carry no frequency: their own timing does
                    # (2026-12-10 review: 100 Hz rows were merged into a 1 kHz burst)
                    seen = _rows_freq(rows)
                    if seen is not None and abs(seen - now) > 0.02 * now:
                        raise ValueError(f"rows at about {seen:.4g} Hz before a burst announced at {now:g} Hz: "
                                         "pass one burst")
                if rows and before and now and abs(now - before) > 1e-6 * before:
                    raise ValueError(f"bursts at {before:g} Hz and {now:g} Hz in one capture: pass one burst "
                                     "(2026-12-09 review: the rows would mix, labelled with the last setting)")
            else:
                _parse_meta(line, cap.meta)
            if line.startswith("# burst=") and "ref_counts=" in line:
                try:
                    refs.append(float(line.split("ref_counts=")[1].split()[0]))
                except (IndexError, ValueError):
                    pass
            continue
        row = _parse_row(line)
        if row is None:
            cap.n_bad_lines += 1
            continue
        if last_idx is not None:
            wrap = int(cap.meta.get("index_wrap", 10000))
            step = (row[0] - last_idx) % wrap
            if (step == 0 or step > wrap // 2) and stale_run < 50:
                stale_run += 1
                cap.n_dup_lines += 1
                continue
        stale_run = 0
        last_idx = row[0]
        rows.append(row)
        if last_phase is not None and last_phase - row[2] > np.pi:
            wraps += 1
            if max_cycles is not None and wraps > max_cycles:   # first wrap only *starts* cycle 1
                stopped_early = True
                break
        last_phase = row[2]
    if rows:
        a = np.array(rows, float)
        cap.index, cap.t_us, cap.phase = a[:, 0], a[:, 1], a[:, 2]
        cap.adc_v, cap.adc_i = a[:, 3], a[:, 4]
    else:
        cap.index = cap.t_us = cap.phase = cap.adc_v = cap.adc_i = np.empty(0)
    if stopped_early and not inspect.isgenerator(lines):
        # a saved file / list: the burst's reference reading comes after its last row — find it
        # (not for a live serial stream, which would block until its deadline)
        for line in it:
            line = line.decode("ascii", errors="replace") if isinstance(line, bytes) else line
            if line.startswith("# burst=") and "ref_counts=" in line:
                try:
                    refs.append(float(line.split("ref_counts=")[1].split()[0]))
                except (IndexError, ValueError):
                    pass
                break
    cap.ref_counts = float(np.mean(refs)) if refs else None
    return cap


def _whole_cycle_slice(phase):
    """Slice covering only complete drive cycles: from the first wrap to the last wrap."""
    wraps = np.where(np.diff(phase) < -np.pi)[0] + 1      # index of first sample after each wrap
    if len(wraps) < 2:
        raise ValueError(
            f"need at least one full drive cycle (two phase wraps), saw {len(wraps)} wrap(s) "
            f"in {len(phase)} samples"
        )
    return slice(wraps[0], wraps[-1])


@dataclass(frozen=True)
class FrontEnd:
    """
    Standalone front end (docs/STANDALONE_TESTER_PLAN.md, Stage 0-verified values). Each ADC
    pin sees its node through  node -r_in- pin,  pin -r_up- v_supply,  pin -r_dn- GND,  so
        pin = gain * node + offset.
    The same network loads node B: a Thevenin source v_th behind r_th, which adds a current
    that must be subtracted from V_B/Rr (up to ~100 % error at Rr = 100 kOhm otherwise).
    Replace the nominal resistor values with measured ones once the board exists.

    buffered=True: a unity follower sits between each node and its divider (Case 1, ch C/D of
    the OPA4134), so the divider does not load node B and I = V_B / Rr exactly.
    """
    r_in: float = 100e3          # node-A divider (and node B's too, unless `b` is given)
    r_up: float = 56e3
    r_dn: float = 56e3
    v_supply: float = 3.3
    buffered: bool = False
    b: tuple = None              # node-B divider (r_in, r_up, r_dn) when it differs from node A's

    @classmethod
    def case1(cls):
        """Case 1 board (docs/CASE1_WIRING.md): followers + 100k/20k/20k dividers, per channel.

        Measured 2026-11-26: ch C (node A) 100k/19.38k/19.43k, ch D (node B) 101k/19.48k/19.51k.
        The two gains differ 0.48 %; using their average read a 988 ohm resistor (meter) as
        998.6 ohm (+1.1 %) on 2026-11-27, so each channel now uses its own. 22k wasn't on hand.
        """
        return cls(r_in=100e3, r_up=19.38e3, r_dn=19.43e3, v_supply=3.32, buffered=True,
                   b=(101e3, 19.48e3, 19.51e3))

    @classmethod
    def from_meta(cls, meta):
        """Pick the front end the firmware declared (`# ... frontend_case=1 ...`)."""
        return cls.case1() if meta.get("frontend_case") == 1 else cls()

    def _res(self, channel):
        return self.b if (channel == "b" and self.b) else (self.r_in, self.r_up, self.r_dn)

    def gain_of(self, channel="a"):
        r_in, r_up, r_dn = self._res(channel)
        return (1 / r_in) / (1 / r_in + 1 / r_up + 1 / r_dn)

    def offset_of(self, channel="a"):
        r_in, r_up, r_dn = self._res(channel)
        return self.v_supply * (1 / r_up) / (1 / r_in + 1 / r_up + 1 / r_dn)

    @property
    def gain(self):
        return self.gain_of("a")

    @property
    def offset(self):
        return self.offset_of("a")

    @property
    def v_th(self):                      # node B's divider as seen from node B (loading term)
        _, r_up, r_dn = self._res("b")
        return self.v_supply * r_dn / (r_up + r_dn)

    @property
    def r_th(self):
        r_in, r_up, r_dn = self._res("b")
        return r_in + r_up * r_dn / (r_up + r_dn)

    def node_from_pin(self, v_pin, channel="a"):
        return (np.asarray(v_pin, float) - self.offset_of(channel)) / self.gain_of(channel)

    def dut(self, v_pin_a, v_pin_b, rr):
        """Pin voltages at node A / node B -> (V across DUT, current through DUT)."""
        va, vb = self.node_from_pin(v_pin_a, "a"), self.node_from_pin(v_pin_b, "b")
        if self.buffered:
            return va - vb, vb / rr
        return va - vb, vb / rr + (vb - self.v_th) / self.r_th


# ----------------------------------------------------------------------------------------
# Capture -> raw dict
# ----------------------------------------------------------------------------------------
def capture_to_raw(cap, A=None, Rr=None, cal_v=None, cal_i=None, loopback=False):
    """
    Build the DATA_CONTRACT.md section 1 raw dict from a parsed Capture.

    A, Rr     : capture settings; default to the firmware's `A_nominal_v` /
                `Rr_ohm_placeholder` from the meta line. Both are placeholders until the
                real circuit exists (see firmware/esp32/README.md) — pass real values then.
    cal_v/cal_i: ChannelCal per channel; default is `ChannelCal.ideal`.
    loopback  : centre each channel on its own sine midpoint (DAC->ADC loopback only).

    I = V_sense / Rr, so with the loopback's shared pin (no real sense R) i == v / Rr.
    """
    A = cap.meta.get("A_nominal_v") if A is None else A
    Rr = cap.meta.get("Rr_ohm_placeholder") if Rr is None else Rr
    if A is None or Rr is None:
        raise ValueError("A and Rr are unknown: no '# ... A_nominal_v=... Rr_ohm_placeholder=...' "
                         "meta line was seen (board wasn't reset?). Pass A= and Rr= explicitly.")

    sl = _whole_cycle_slice(cap.phase)
    counts_v, counts_i, phase = cap.adc_v[sl], cap.adc_i[sl], cap.phase[sl]

    vref = cap.meta.get("vref", ADC_VREF_DEFAULT)
    if loopback:
        cal_v = cal_v or ChannelCal.centered_on(counts_v, vref)
        cal_i = cal_i or ChannelCal.centered_on(counts_i, vref)
    else:
        cal_v = cal_v or ChannelCal.ideal(vref)
        cal_i = cal_i or ChannelCal.ideal(vref)

    return {
        "v": cal_v.to_volts(counts_v),
        "i": cal_i.to_volts(counts_i) / Rr,
        "phase": phase,
        "A": float(A),
        "Rr": float(Rr),
    }


def drive_phase_shift(node_a, phase):
    """Angle d (rad) with node_a ~ A*sin(phase + d), from the drive-frequency component over
    whole cycles. Node A IS the drive, so phase + d is the true drive phase."""
    z = np.mean((node_a - np.mean(node_a)) * np.exp(-1j * phase))
    return float(np.angle(2j * z))


def frontend_to_raw(cap, Rr=None, A=None, cal_a=None, cal_b=None, fe=None, align_phase=True, info=None):
    """
    Raw dict for the standalone front end: adc_v = node A pin, adc_i = node B pin.
    Rr defaults to the meta line's `Rr_ohm_placeholder` (Stage 1 picks Rr with a jumper, so
    pass the value actually plugged in). A defaults to the MEASURED drive amplitude — half
    the 1st-99th percentile span of node A — which is what calibrate() should normalise by.
    fe defaults to the front end the meta line declares (FrontEnd.from_meta).

    align_phase: shift the firmware's clock-based phase labels so node A reads +A*sin(phase).
    The labels carry a constant timing offset (2026-11-27: ~14 deg at 1 kHz from the DMA
    interrupt latency, ~2.6 deg at 50 Hz); node A is the drive itself, so its measured phase
    is the drive phase (CLAUDE.md design decision #2) — not the DUT loop's geometry. V/I are
    untouched. Pass a dict as `info` to get the applied shift back (`phase_shift_deg`).
    """
    fe = FrontEnd.from_meta(cap.meta) if fe is None else fe
    Rr = cap.meta.get("Rr_ohm_placeholder") if Rr is None else Rr
    if Rr is None:
        raise ValueError("Rr is unknown: pass Rr= (the sense resistor actually connected).")
    cal_a, cal_b, drift = ref_corrected(cap, cal_a, cal_b)
    if info is not None:
        info["ref_drift_counts"] = drift
    sl = _whole_cycle_slice(cap.phase)
    vref = cap.meta.get("vref", ADC_VREF_DEFAULT)
    absolute = ChannelCal(0.0, vref / ADC_MAX)          # pin volts, not centred
    pin_a = (cal_a or absolute).to_volts(cap.adc_v[sl])
    pin_b = (cal_b or absolute).to_volts(cap.adc_i[sl])
    c = trapezoid_gain(cap.meta)
    if c != 1.0:                                        # undo the alignment's loss on A's fundamental
        basis = np.c_[np.sin(cap.phase[sl]), np.cos(cap.phase[sl])]
        coef = np.linalg.lstsq(basis, pin_a - pin_a.mean(), rcond=None)[0]
        pin_a = pin_a + (1.0 / c - 1.0) * (basis @ coef)
    v, i = fe.dut(pin_a, pin_b, Rr)
    node_a = fe.node_from_pin(pin_a, "a")
    if A is None:
        lo, hi = np.percentile(node_a, [1, 99])
        A = (hi - lo) / 2
    phase = cap.phase[sl]
    shift = drive_phase_shift(node_a, phase) if align_phase else 0.0
    if info is not None:
        info["phase_shift_deg"] = float(np.degrees(shift))
    if shift:
        phase = np.mod(phase + shift, 2 * np.pi)
    return {"v": v, "i": i, "phase": phase, "A": float(A), "Rr": float(Rr)}


MAX_REF_DRIFT_COUNTS = 150     # ~1.4 V at a node: far beyond any offset drift seen, short of a floating pin


def ref_corrected(cap, cal_a, cal_b):
    """
    (cal_a, cal_b, drift) with the offset drift since the zero capture added to both channels.
    The node offsets wander by up to ~0.25 V within minutes, the same way on both channels
    (2026-11-27; likely the ESP32 3V3 that feeds every divider — the ADC reads against its own
    reference, so it isn't ratiometric). case1_frontend_mf reads a third, identical divider
    whose input sits at GND (GPIO32) after every burst; its move since the zero capture is the
    channels' move. No-op (drift None) unless both the capture and the zero cal carry a reading
    (a warning when only one does). A move over MAX_REF_DRIFT_COUNTS is refused: the offsets
    have moved 27 counts at most (0.25 V at a node), and a GPIO32 left floating would shift both
    nodes by volts (2026-12-09 review).
    """
    if cal_a is None or cal_b is None:
        return cal_a, cal_b, None
    if (cap.ref_counts is None) != (cal_a.ref_counts is None):
        import warnings
        warnings.warn("only one of the capture and the zero-cal has the GPIO32 reference reading: no drift "
                      "correction (take both with case1_frontend_mf)", stacklevel=2)
    if cap.ref_counts is None or cal_a.ref_counts is None:
        return cal_a, cal_b, None
    d = cap.ref_counts - cal_a.ref_counts
    if abs(d) > MAX_REF_DRIFT_COUNTS:
        raise ValueError(f"the GPIO32 reference moved {d:+.0f} counts since the zero-cal ({cal_a.ref_counts:.0f} -> "
                         f"{cap.ref_counts:.0f}): check its divider wiring, then take a new zero-cal")
    return (replace(cal_a, offset_counts=cal_a.offset_counts + d),
            replace(cal_b, offset_counts=cal_b.offset_counts + d), float(d))


def zero_cal(cap, fe=None, max_b_ratio=0.02):
    """
    (cal_a, cal_b) from a capture taken with NO DUT plugged in (Rr still to GND).
    The ESP32 ADC reads ~0.17 V low on this board (2026-11-26: P1/P2 1.508 V on a meter,
    1654/1658 counts ~ 1.33 V ideal) — that shifts node B by ~-2 V and wrecks I = V_B/Rr.
    With no DUT, node B is exactly 0 V and node A is a sine centred on ~0 V (DAC_CENTER is
    trimmed), so each channel's whole-cycle mean is where node = 0 V, i.e. pin = fe.offset.
    Only the offset is fitted; the slope stays ideal (V/I ratios don't depend on it).
    Refuses a capture whose node B follows the drive (a DUT was plugged in).
    """
    fe = FrontEnd.from_meta(cap.meta) if fe is None else fe
    sl = _whole_cycle_slice(cap.phase)
    a, b, ph = (np.asarray(x[sl], float) for x in (cap.adc_v, cap.adc_i, cap.phase))
    basis = np.c_[np.sin(ph), np.cos(ph), np.ones_like(ph)]
    amp = [np.hypot(*np.linalg.lstsq(basis, x, rcond=None)[0][:2]) for x in (a, b)]
    if amp[1] > max_b_ratio * amp[0]:
        raise ValueError(f"zero capture: node B follows the drive ({amp[1]:.0f} vs {amp[0]:.0f} counts) "
                         "— take it with no DUT plugged in")
    vref = cap.meta.get("vref", ADC_VREF_DEFAULT)
    ca, cb = ChannelCal.zeroed(a, fe.offset_of("a"), vref), ChannelCal.zeroed(b, fe.offset_of("b"), vref)
    if cap.ref_counts is not None:                 # remember where the reference sat at zero time
        ca, cb = replace(ca, ref_counts=cap.ref_counts), replace(cb, ref_counts=cap.ref_counts)
    return ca, cb


# ----------------------------------------------------------------------------------------
# sources: file and serial
# ----------------------------------------------------------------------------------------
def load_capture(path, max_cycles=None):
    """Parse a saved capture (the same text the board prints) — for replay without hardware."""
    with open(path, "r", errors="replace") as fh:
        return parse_capture(fh, max_cycles=max_cycles)


def _serial_lines(ser, deadline):
    """Lines from an open port until `deadline`. Bulk reads, not readline(): byte-by-byte reads
    can't keep up with a 921600 stream, and the CP2102's buffer then overflows (garbled rows)."""
    buf = b""
    while time.monotonic() < deadline:
        chunk = ser.read(ser.in_waiting or 1)      # b"" on the port's read timeout
        if not chunk:
            continue
        buf += chunk
        *complete, buf = buf.split(b"\n")
        for line in complete:
            yield line


def reset_board(ser):
    """Reset an ESP32 DevKit through its auto-reset circuit (EN low while RTS is asserted and DTR
    isn't), then drop whatever was buffered. Opening the port alone doesn't reset it on macOS."""
    ser.dtr = False
    ser.rts = True
    time.sleep(0.1)
    ser.rts = False
    time.sleep(0.05)
    ser.reset_input_buffer()


def read_capture(port, baud=BAUD, n_cycles=4, timeout_s=15.0, frontend=False, **raw_kwargs):
    """
    Open `port`, reset the board (so the `# ...` settings line arrives fresh), read `n_cycles`
    full drive cycles, return the raw dict. If your adapter can't reset the board, pass A= and
    Rr= (via raw_kwargs) explicitly.
    """
    try:
        import serial              # pyserial; imported lazily so the ML side never needs it
    except ImportError as e:
        raise ImportError("pyserial is required for live capture: pip install pyserial") from e

    with serial.Serial(port, baud, timeout=1.0) as ser:
        reset_board(ser)
        lines = _serial_lines(ser, time.monotonic() + timeout_s)
        cap = parse_capture(lines, max_cycles=n_cycles)
        if cap.ref_counts is None and "ref_gpio" in cap.meta:
            # case1_frontend_mf reads its offset reference after the burst; stopping at n_cycles
            # left it unread and the drift correction off (2026-12-09 review): wait for it
            for line in lines:
                line = line.decode("ascii", errors="replace").strip()
                if line.startswith("# burst=") and "ref_counts=" in line:
                    try:
                        cap.ref_counts = float(line.split("ref_counts=")[1].split()[0])
                    except (IndexError, ValueError):
                        pass
                    break
    return frontend_to_raw(cap, **raw_kwargs) if frontend else capture_to_raw(cap, **raw_kwargs)


# ----------------------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--port", help="serial port, e.g. /dev/cu.usbserial-0001")
    src.add_argument("--file", help="saved capture text file")
    ap.add_argument("--cycles", type=int, default=4, help="full drive cycles to read (default 4)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--loopback", action="store_true", help="centre channels on their sine midpoint")
    mode.add_argument("--frontend", action="store_true", help="standalone front end: adc_v = node A, adc_i = node B")
    ap.add_argument("--rr", type=float, help="sense resistor actually connected, ohms (--frontend)")
    ap.add_argument("--fe", choices=("stage1", "case1"),
                    help="front-end constants (--frontend); default: from the meta line's frontend_case")
    ap.add_argument("--zero", metavar="FILE",
                    help="no-DUT capture: zero each ADC channel's offset from it (--frontend)")
    ap.add_argument("--verify", action="store_true", help="run calibrate->features->verify on the capture")
    args = ap.parse_args(argv)

    kw = dict(Rr=args.rr) if args.frontend else dict(loopback=args.loopback)
    if args.frontend and args.fe:
        kw["fe"] = FrontEnd.case1() if args.fe == "case1" else FrontEnd()
    if args.frontend and args.zero:
        zcap = load_capture(args.zero)
        kw["cal_a"], kw["cal_b"] = zero_cal(zcap, fe=kw.get("fe"))
        print(f"zero-cal from {args.zero}: offset A {kw['cal_a'].offset_counts:.1f}, "
              f"B {kw['cal_b'].offset_counts:.1f} counts")
    if args.port:
        raw = read_capture(args.port, n_cycles=args.cycles, frontend=args.frontend, **kw)
    else:
        cap = load_capture(args.file, max_cycles=args.cycles)
        if cap.n_bad_lines:
            print(f"skipped {cap.n_bad_lines} malformed line(s)")
        if cap.n_dup_lines:
            print(f"dropped {cap.n_dup_lines} repeated/stale row(s) (serial buffer overflow)")
        if cap.meta.get("frontend_case") is None and args.frontend and not args.fe:
            print("WARNING: no meta line in the capture -> front end unknown, using the standalone "
                  "constants (Case 1 volts will be ~2.5x too small). Pass --fe case1 or recapture.")
        info = {}
        raw = frontend_to_raw(cap, info=info, **kw) if args.frontend else capture_to_raw(cap, **kw)
        if info:
            print(f"drive phase: labels shifted {info['phase_shift_deg']:+.1f} deg to match node A")
        if info.get("ref_drift_counts") is not None:
            print(f"offset drift since the zero capture (reference divider): {info['ref_drift_counts']:+.1f} counts, "
                  "subtracted from both channels")

    print(f"samples: {len(raw['v'])}   A={raw['A']:.4f} V   Rr={raw['Rr']:g} ohm")
    print(f"v range: {raw['v'].min():+.3f} .. {raw['v'].max():+.3f} V   "
          f"phase: {raw['phase'].min():.3f} .. {raw['phase'].max():.3f} rad")

    if args.verify:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "vi_ml"))
        import verify
        ml = verify.verify(raw)
        print(ml)
        if args.frontend:
            import autorange
            final = autorange.judge(raw, ml)
            print(f"=> {final['verdict']} ({final['range']}): {final['reason']}")
            note = autorange.type_note(final)
            if note:
                print(note)


if __name__ == "__main__":
    main()
