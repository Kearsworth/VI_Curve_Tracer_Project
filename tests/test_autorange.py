"""hardware/autorange.py planning: the same (frequency, Rr) choice synth trains with, from one
1 kHz measurement. No hardware needed."""
import json

import numpy as np
import pytest

import autorange
import synth
import verify

W1K = 2 * np.pi * 1000.0


def _plan(z):
    return autorange.plan(z, 1000.0, nonlinear=False)


@pytest.mark.parametrize("z, want", [
    (988 + 0j, (1000.0, 1000.0)),                       # resistor near Rr 1k
    (50 + 0j, (1000.0, 220.0)),                         # small R -> smallest Rr
    (200e3 + 0j, (1000.0, 100000.0)),                   # big R -> largest Rr
    (-1j / (W1K * 100e-9), (1000.0, 1000.0)),           # 0.1 uF: X 1.6k at 1 kHz
    (-1j / (W1K * 1e-9), (1000.0, 100000.0)),           # 1 nF: X 159k -> Rr 100k
    (1j * W1K * 100e-3, (1000.0, 1000.0)),              # 100 mH: X 628 ohm
])
def test_plan_matches_the_part(z, want):
    f, rr = _plan(z)
    assert (round(f, 3), rr) == want


def test_big_capacitor_goes_to_low_frequency_and_small_rr():
    # 1000 uF: X 0.16 ohm at 1 kHz; readable only near 1 Hz with 220 ohm (X 159 ohm)
    f, rr = _plan(-1j / (W1K * 1000e-6))
    assert f == pytest.approx(1.0) and rr == 220.0
    f, rr = _plan(-1j / (W1K * 47e-6))                  # 47 uF -> tens of Hz
    assert 3 < f < 40 and rr == 220.0


def test_nonlinear_parts_stay_at_the_training_condition():
    assert autorange.plan(-1j / (W1K * 1e-3), 1000.0, nonlinear=True) == (synth.DEFAULT_F, synth.DEFAULT_RR)


def test_frequencies_are_ones_the_firmware_can_make():
    for f in synth.TEST_FREQS_HZ:
        m = 1000.0 / f
        assert abs(m - round(m)) < 1e-9 and 1 <= round(m) <= 1000


def test_z_model_extrapolates_r_c_and_l():
    zc = autorange.z_model(complex(80, -1600), 1000.0)          # lossy C
    assert zc(100.0).imag == pytest.approx(-16000, rel=1e-6) and zc(100.0).real == pytest.approx(80)
    zl = autorange.z_model(complex(30, 628), 1000.0)            # L + DCR
    assert zl(100.0).imag == pytest.approx(62.8, rel=1e-6)
    zr = autorange.z_model(complex(1000, 20), 1000.0)           # nearly resistive
    assert abs(zr(1.0)) == pytest.approx(abs(complex(1000, 20)))


def test_harmonics_separate_diodes_from_linear_parts():
    rng = np.random.default_rng(4)
    thd = {c: [autorange.current_thd(synth.generate_sample(c, "good", rng)) for _ in range(10)]
           for c in ("R", "C", "L", "D", "LED")}
    for c in ("R", "C", "L"):
        assert max(thd[c]) < autorange.NONLINEAR_THD, (c, max(thd[c]))
    for c in ("D", "LED"):
        assert min(thd[c]) > autorange.NONLINEAR_THD, (c, min(thd[c]))


def _small_current_capture(amp_counts, phi):
    """The 2026-12-01 no-DUT capture with a sine of amp_counts added to node B: a resistor far
    above Rr. 5 counts ~ 100 kohm at Rr 1k (46 mV at node B)."""
    import os
    import reader
    path = os.path.join(os.path.dirname(__file__), "..", "hardware", "captures",
                        "2026-12-01_mf1k_zero_ref_noDUT_1nF.txt")
    lines = []
    for line in open(path):
        p = line.rstrip("\n").split(",")
        if len(p) == 5 and line[:1].isdigit():
            p[4] = str(int(round(float(p[4]) + amp_counts * np.sin(float(p[2]) + phi))))
            line = ",".join(p) + "\n"
        lines.append(line)
    zero = reader.zero_cal(reader.load_capture(path))
    return reader.frontend_to_raw(reader.parse_capture(lines), Rr=1022.0, cal_a=zero[0], cal_b=zero[1])


@pytest.mark.parametrize("phi", [0.0, 1.6, 3.1, 4.7])
def test_noise_harmonics_of_a_small_current_are_not_a_diode(phi):
    # 2026-12-01: auto started at Rr 1k with a good 100 kohm read harmonics 0.21-0.24 (the current
    # sits near the noise), called it nonlinear, never moved Rr and answered FAULTY
    raw = _small_current_capture(5, phi)
    assert autorange.current_thd(raw) > autorange.NONLINEAR_THD      # the old check was fooled
    assert not autorange.is_nonlinear(raw)
    out = autorange.judge(raw, ML)
    assert (out["verdict"], out["range"]) == ("OUT_OF_RANGE", "above"), out["reason"]


def test_real_diodes_and_leds_stay_nonlinear_with_the_noise_check():
    import eval_real
    rows = [r for r in eval_real.load_labels() if r["component"] in ("D", "LED")]
    assert rows
    for row in rows:
        assert autorange.is_nonlinear(eval_real.raw_for(row)), row["file"]
    rng = np.random.default_rng(4)
    for c in ("D", "LED"):
        for _ in range(10):
            assert autorange.is_nonlinear(synth.generate_sample(c, "good", rng)), c


# ---- judge(): the model's verdict only where it applies (real captures, 2026-11-27) ----------
ML = {"verdict": "ML", "confidence": 1.0}   # stand-in, sure of itself: judge passes "ML" through


def _judge(name, ml=ML):
    import eval_real
    row = next(r for r in eval_real.load_labels() if r["file"] == name)
    return autorange.judge(eval_real.raw_for(row), ml)


@pytest.mark.parametrize("name, verdict, rng", [
    ("2026-11-27_mf1k_R10.txt", "OUT_OF_RANGE", "below"),           # good 10 ohm at Rr 221: short-like shape
    ("2026-11-27_mf1k_R47.txt", "OUT_OF_RANGE", "below"),
    ("2026-11-27_mf1k_R1k_at_Rr10k.txt", "OUT_OF_RANGE", "below"),  # right part, wrong Rr
    ("2026-11-27_mf1k_R470k.txt", "OUT_OF_RANGE", "above"),
    ("2026-11-27_mf1k_R1M.txt", "OUT_OF_RANGE", "above"),           # good 1 Mohm at Rr 101k: open-like shape
    ("2026-11-27_1k_open.txt", "FAULTY", "open"),
    ("2026-11-27_1k_short.txt", "FAULTY", "short"),
    ("2026-11-27_mf1k_short.txt", "FAULTY", "short"),
    ("2026-11-27_mf1k_R100.txt", "ML", "ok"),                       # ends of the trained range stay with the model
    ("2026-11-27_mf1k_R300k.txt", "ML", "ok"),
    ("2026-11-27_mf1k_R3.3k.txt", "ML", "ok"),
    ("2026-11-27_1k_C100n.txt", "ML", "ok"),
    ("2026-11-27_mf1k_LED_fwd_ref.txt", "ML", "nonlinear"),
    ("2026-11-27_1k_D1N4148_rev.txt", "ML", "nonlinear"),
])
def test_judge_on_real_captures(name, verdict, rng):
    out = _judge(name)
    assert (out["verdict"], out["range"]) == (verdict, rng), out["reason"]


def test_judge_keeps_every_scored_real_capture_with_the_model():
    # the range rule must not take over any part the model is scored on
    import eval_real
    for row in eval_real.load_labels():
        if row["health"] in ("good", "faulty"):
            out = autorange.judge(eval_real.raw_for(row), ML)
            assert out["verdict"] in ("ML", "FAULTY"), (row["file"], out["reason"])
            if out["verdict"] == "FAULTY":
                assert row["health"] == "faulty", (row["file"], out["reason"])


def test_type_note_warns_whenever_the_answer_is_not_good():
    # type_rf knows good parts only: an open read "LED" on the board (2026-12-14). Every printed
    # answer other than GOOD carries the warning; a GOOD answer doesn't
    good = {"verdict": "GOOD", "confidence": 0.99, "type": "R"}
    faulty = {"verdict": "FAULTY", "confidence": 0.99, "type": "LED"}
    assert autorange.type_note(_judge("2026-11-27_mf1k_R100.txt", good)) is None
    for name, ml, word in [("2026-11-27_1k_open.txt", faulty, "open"),
                           ("2026-11-27_mf1k_short.txt", faulty, "short"),
                           ("2026-11-27_mf1k_R10.txt", good, "OUT_OF_RANGE"),
                           ("2026-11-27_mf1k_R100.txt", faulty, "FAULTY")]:
        note = autorange.type_note(_judge(name, ml))
        assert note and ml["type"] in note and word in note, (name, note)


# ---- REVIEW: the model's verdict only where it is sure (verify.REVIEW_BAND) ----------------
def _ml(p_faulty):
    """A verify() result with this p_faulty."""
    if p_faulty >= 0.5:
        return {"verdict": "FAULTY", "confidence": p_faulty}
    return {"verdict": "GOOD", "confidence": 1 - p_faulty}


@pytest.mark.parametrize("name, rng", [
    ("2026-11-27_mf1k_R3.3k.txt", "ok"),
    ("2026-11-27_1k_C100n.txt", "ok"),
    ("2026-11-27_mf1k_LED_fwd_ref.txt", "nonlinear"),
])
@pytest.mark.parametrize("p, verdict", [
    (0.05, "GOOD"), (0.29, "GOOD"), (0.30, "REVIEW"), (0.50, "REVIEW"), (0.69, "REVIEW"),
    (0.70, "FAULTY"), (0.95, "FAULTY"),
])
def test_unsure_model_gives_review_where_its_verdict_applies(name, rng, p, verdict):
    assert verify.REVIEW_BAND == (0.3, 0.7)     # the band these cases are written for
    out = _judge(name, _ml(p))
    assert (out["verdict"], out["range"]) == (verdict, rng), out["reason"]
    if verdict == "REVIEW":
        assert f"leans {_ml(p)['verdict']}" in out["reason"]


@pytest.mark.parametrize("name, verdict, rng", [
    ("2026-11-27_mf1k_R10.txt", "OUT_OF_RANGE", "below"),   # the measurement is the problem: fix Rr
    ("2026-11-27_mf1k_R1M.txt", "OUT_OF_RANGE", "above"),
    ("2026-11-27_1k_open.txt", "FAULTY", "open"),           # open / short come from the lock-in
    ("2026-11-27_mf1k_short.txt", "FAULTY", "short"),
])
def test_range_rules_come_before_review(name, verdict, rng):
    out = _judge(name, _ml(0.5))
    assert (out["verdict"], out["range"]) == (verdict, rng), out["reason"]



# ---- board I/O: a burst captured after the command, never one the PC still held ------------
class _FakeBoard:
    """Serial stand-in: `held` is what the PC still has from before the command; the board
    answers each command line with `# ok`, then sends `fresh`. The first `deaf` writes get lost
    (a board that was just reset is still booting)."""

    def __init__(self, held, fresh, deaf=0):
        self.buf, self.fresh, self.deaf, self.writes = bytearray(held), fresh, deaf, []

    @property
    def in_waiting(self):
        return len(self.buf)

    def read(self, n):
        if not self.buf:
            import time
            time.sleep(0.01)
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def reset_input_buffer(self):
        self.buf.clear()

    def write(self, data):
        self.writes.append(data)
        if len(self.writes) <= self.deaf:
            return
        for cmd in data.decode().split("\n"):
            if cmd:
                self.buf += f"# ok cmd='{cmd}' freq_hz=1000.0000 decim=1 burst_cycles=32\n".encode()
        self.buf += self.fresh


def _burst(counts):
    return (f"# drive_freq_hz=1000.0000 burst_cycles=32\n0,0,0.0000,{counts},{counts}\n"
            f"# burst=1 lines=1 cycles=32\n").encode()


def test_burst_held_from_before_the_command_is_skipped():
    # 2026-12-02: after the Rr move the PC held junk and old data; only what follows `# ok` counts
    board = _FakeBoard(b"\0" * 500 + _burst(111), _burst(222))
    lines = autorange.read_burst(board, 1000.0, timeout=3, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines and "0,0,0.0000,111,111" not in lines


def test_command_is_sent_again_until_the_board_answers():
    board = _FakeBoard(b"", _burst(222), deaf=1)
    lines = autorange.read_burst(board, 1000.0, timeout=4, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines and len(board.writes) == 2


def test_without_a_command_the_first_matching_burst_is_taken():
    # collect.py and freq_sweep.py read follow-up bursts this way
    board = _FakeBoard(_burst(111), b"")
    assert "0,0,0.0000,111,111" in autorange.read_burst(board, 1000.0, timeout=2)


class _TimedBoard(_FakeBoard):
    """_FakeBoard whose answer arrives later and in pieces: `script(cmd_text)` gives a list of
    (seconds after the write, bytes) for each write (2026-12-02 review: answers never arrive
    inside write() on a real port)."""

    def __init__(self, script):
        super().__init__(b"", b"")
        self.script, self.queue = script, []

    def _release(self):
        import time
        now = time.monotonic()
        while self.queue and self.queue[0][0] <= now:
            self.buf += self.queue.pop(0)[1]

    @property
    def in_waiting(self):
        self._release()
        return len(self.buf)

    def read(self, n):
        self._release()
        return super().read(n)

    def write(self, data):
        import time
        self.writes.append(data)
        t0 = time.monotonic()
        self.queue += [(t0 + dt, b) for dt, b in self.script(data.decode(), len(self.writes))]
        self.queue.sort(key=lambda q: q[0])


def _ok(cmd):
    return f"# ok cmd='{cmd}' freq_hz=1000.0000 decim=1 burst_cycles=32\n".encode()


def test_junk_error_flushed_by_the_leading_newline_is_not_fatal():
    # the leading "\n" of a command pushes out junk the board held; it answers `# error` about it
    def script(cmd, k):
        return [(0.05, b"# error unknown command 'x' (use: f <hz> | n <cycles> | ?)\n" + _ok("f 1000")
                 + _ok("n 32") + _burst(222))]
    lines = autorange.read_burst(_TimedBoard(script), 1000.0, timeout=3, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines


def test_an_error_about_our_own_line_is_raised():
    def script(cmd, k):
        return [(0.05, b"# error unknown command 'q 5' (use: f <hz> | n <cycles> | ?)\n")]
    with pytest.raises(RuntimeError):
        autorange.read_burst(_TimedBoard(script), 1000.0, timeout=3, command="\nq 5\n")


def test_every_line_of_the_command_must_be_answered():
    # booting board lost `f 1` but answered `n 4`: the old code took that as done and waited at
    # the wrong frequency until it timed out
    def script(cmd, k):
        if k == 1:
            return [(0.05, _ok("n 4") + _burst(111))]
        return [(0.05, _ok("f 1") + _ok("n 4")),
                (0.1, b"# drive_freq_hz=1.0000 burst_cycles=4\n0,0,0.0000,333,333\n# burst=1 lines=1 cycles=4\n")]
    board = _TimedBoard(script)
    lines = autorange.read_burst(board, 1.0, timeout=4, command="\nf 1\nn 4\n")
    assert "0,0,0.0000,333,333" in lines and len(board.writes) == 2


def test_no_second_command_while_the_answer_is_arriving():
    # the answer starts just before the 1 s resend and ends just after: sending again would make
    # the board settle again (up to 2 s at 1 Hz)
    def script(cmd, k):
        return [(0.97, b"# o"), (1.0, b"k cmd='f 1000'"), (1.03, b" freq_hz=1000.0000\n" + _ok("n 32")),
                (1.1, _burst(222))]
    board = _TimedBoard(script)
    lines = autorange.read_burst(board, 1000.0, timeout=4, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines and len(board.writes) == 1


class _HeldUpBoard(_TimedBoard):
    """_TimedBoard whose empty read just before the 1 s resend returns only at 1.06 s: the PC was
    held up between reading and deciding, as on a loaded machine (2026-12-10: the test above failed
    once while three evaluations ran beside it)."""

    def __init__(self, script):
        super().__init__(script)
        self.t_write = float("inf")                 # read_burst reads once before it first writes

    def write(self, data):
        import time
        self.t_write = time.monotonic()
        super().write(data)

    def read(self, n):
        import time
        out = super().read(n)
        t = time.monotonic() - self.t_write
        if not out and 0.9 < t < 1.0:
            time.sleep(1.06 - t)
        return out


def test_no_resend_when_the_answer_came_while_the_pc_was_held_up():
    def script(cmd, k):
        return [(0.97, b"# o"), (1.0, b"k cmd='f 1000'"), (1.03, b" freq_hz=1000.0000\n" + _ok("n 32")),
                (1.1, _burst(222))]
    board = _HeldUpBoard(script)
    lines = autorange.read_burst(board, 1000.0, timeout=4, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines and len(board.writes) == 1


def test_junk_without_a_newline_does_not_hold_the_command_back():
    # 2026-12-02: a reopened port gave ~24 kB of NULs; the answer then arrives glued to them
    board = _FakeBoard(b"\0" * 24000, _burst(222))
    lines = autorange.read_burst(board, 1000.0, timeout=3, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines and len(board.writes) == 1


# ---- 2026-12-09 review of the real-data path: auto_flow, opens at Rr 101k, lost rows ------------
G = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
ACT = dict(zip(synth.RR_OPTIONS, autorange.DEFAULT_RR_VALUES))      # nominal -> ohm on the board


def _zener(vz, nvt_z, rp):
    """A Zener as synth draws them (_nonlinear_ideal): forward diode, soft reverse knee, leakage rp."""
    is_ = synth._Is_for_vf(0.7, 1.8)
    return lambda vd: (lambda i, di: (i + vd / rp, di + 1 / rp))(*synth._zener(vd, is_, 1.8, vz, nvt_z))


def _board(rng, comp=None, p=None, cur=None):
    """auto_flow's capture_at on synth's board model: the part at (f, rr), drive and ADC as trained."""
    def capture_at(f, rr):
        a, drive = synth.draw_drive(rng)
        if cur is None:
            v, i = synth._linear_at(comp, p, f, rr, a, G, drive)
        else:
            vs = a * (np.sin(G) + sum(h * np.sin(k * G + ph) for k, h, ph in drive))
            i, _ = cur(synth._solve_loadline(vs, rr, cur))
            v = vs - i * rr
        raw = synth.board_capture(v, i, rr, f, a, rng)
        return None, None, raw, autorange.lockin_z(raw), autorange.current_thd(raw)
    return capture_at


def _flow(capture_at, start):
    moves = []
    out = autorange.auto_flow(capture_at, ACT[start], ACT, lambda want, now: moves.append(want),
                              log=lambda m: None)
    return out, moves


@pytest.mark.parametrize("start", [100000.0, 220.0])
@pytest.mark.parametrize("r", [110, 150, 193, 245, 1942, 49e3, 96e3, 180e3])
def test_resistors_range_right_from_either_end_of_the_jumper(start, r):
    # probed at 101k, a 193 ohm part read ~500 ohm of noise; the plan stopped at Rr 1k and the
    # re-plan skipped resistive readings, so the answer was OUT_OF_RANGE
    (_, _, raw, _, _, f, rr, nonlinear), _ = _flow(_board(np.random.default_rng(int(r)), "R", {"R": r}), start)
    out = autorange.judge(raw, {"verdict": "GOOD", "confidence": 1.0})
    assert not nonlinear and out["verdict"] == "GOOD", (rr, out["reason"])


@pytest.mark.parametrize("start", [100000.0, 10000.0])
@pytest.mark.parametrize("vz, nvt_z, rp", [(2.4, 0.25, 50e3), (2.7, 0.2, 40e3), (3.3, 0.1, 1e6)])   # good by synth's datasheet rule
def test_zeners_found_at_a_high_rr_are_measured_where_synth_trains_them(start, vz, nvt_z, rp):
    # at Rr 10k/100k a Zener's current can look almost sinusoidal: it used to be ranged as a resistor
    # and judged at 10k/100k. Now it ends at 1 kHz with Rr 1k. (The softest 2.4 V knee reads harmonics
    # 0.13-0.16 there, either side of NONLINEAR_THD, so the nonlinear flag itself isn't asserted.)
    (_, _, raw, _, _, f, rr, _), moves = _flow(_board(np.random.default_rng(3), cur=_zener(vz, nvt_z, rp)), start)
    assert (f, rr) == (1000.0, ACT[1000.0]) and moves[-1] == ACT[1000.0]
    assert autorange.judge(raw, {"verdict": "GOOD", "confidence": 1.0})["verdict"] == "GOOD"


def test_a_clean_reading_in_range_keeps_the_jumper_where_it_is():
    # runs of similar parts: a 96 kohm resistor read at Rr 101k needs no trip to Rr 1k
    (_, _, _, _, _, f, rr, nonlinear), moves = _flow(_board(np.random.default_rng(4), "R", {"R": 96e3}), 100000.0)
    assert moves == [] and (f, rr) == (1000.0, ACT[100000.0]) and not nonlinear


def test_a_diode_seen_on_the_way_is_measured_where_synth_trains_it():
    # canned: the probe at Rr 1k looks like 4.7 kohm (plan: Rr 10k), the reading there is a diode
    rng = np.random.default_rng(5)
    lin, dio = _board(rng, "R", {"R": 4.7e3}), _board(rng, cur=lambda vd: synth._diode(vd, synth._Is_for_vf(0.65, 1.8), 1.8))
    taken = []

    def capture_at(f, rr):
        taken.append((f, rr))
        return lin(f, rr) if len(taken) == 1 else dio(f, rr)

    (_, _, _, _, _, f, rr, nonlinear), moves = _flow(capture_at, 1000.0)
    assert nonlinear and (f, rr) == (1000.0, ACT[1000.0]) and moves == [ACT[10000.0], ACT[1000.0]]


def _diode_board(rng):
    return _board(rng, cur=lambda vd: synth._diode(vd, synth._Is_for_vf(0.65, 1.8), 1.8))


def _forced_flags(forced, monkeypatch):
    """is_nonlinear, except for the captures numbered in `forced` (1-based: True / False), e.g. the
    noise of a small current reading as a diode (docs/DESIGN.md: about 1 in 163 above |Z|/Rr 100)."""
    real, n = autorange.is_nonlinear, {"k": 0}

    def flag(raw):
        n["k"] += 1
        return forced[n["k"]] if n["k"] in forced else real(raw)
    monkeypatch.setattr(autorange, "is_nonlinear", flag)


def test_a_resistor_whose_small_current_looked_like_a_diode_is_ranged(monkeypatch):
    # 2026-12-10 review: a 100 kohm resistor probed at Rr 220 (|Z|/Rr ~460) whose noise looked like
    # a diode went to 1 kHz / Rr 1k, was never ranged, and showed "nonlinear" with OUT_OF_RANGE
    _forced_flags({1: True}, monkeypatch)
    taken, board = [], _board(np.random.default_rng(6), "R", {"R": 100e3})

    def capture_at(f, rr):
        taken.append((f, rr))
        return board(f, rr)

    (_, _, raw, _, _, f, rr, nonlinear), moves = _flow(capture_at, 220.0)
    assert not nonlinear and (f, rr) == (1000.0, ACT[100000.0]) and moves == [ACT[1000.0], ACT[100000.0]]
    assert autorange.judge(raw, {"verdict": "GOOD", "confidence": 1.0})["verdict"] == "GOOD"


def test_harmonics_in_a_real_current_are_believed(monkeypatch):
    # a soft Zener knee reads either side of NONLINEAR_THD from burst to burst: one burst with a real
    # current is enough, and the part is judged at 1 kHz / Rr 1k even if that burst's harmonics are low
    _forced_flags({1: True, 2: False}, monkeypatch)
    taken, board = [], _board(np.random.default_rng(8), cur=_zener(2.4, 0.25, 50e3))

    def capture_at(f, rr):
        taken.append((f, rr))
        return board(f, rr)

    (_, _, raw, z, _, f, rr, nonlinear), moves = _flow(capture_at, 1000.0)
    assert abs(z) / ACT[1000.0] < autorange.RATIO_HI
    assert nonlinear and (f, rr) == (1000.0, ACT[1000.0]) and taken == [(1000.0, ACT[1000.0])] * 2 and moves == []


@pytest.mark.parametrize("start", [1000.0, 100000.0])
def test_a_diode_is_judged_on_a_burst_at_rr_1k(start):
    dio, taken = _diode_board(np.random.default_rng(7)), []

    def capture_at(f, rr):
        taken.append((f, rr))
        return dio(f, rr)

    (_, _, _, _, _, f, rr, nonlinear), moves = _flow(capture_at, start)
    assert nonlinear and (f, rr) == (1000.0, ACT[1000.0])
    assert taken == [(1000.0, ACT[start]), (1000.0, ACT[1000.0])]


def test_an_open_at_rr_101k_is_open_despite_crosstalk():
    # crosstalk and the socket's few pF gave 14 of 300 synth opens a measurable current: OUT_OF_RANGE
    rng = np.random.default_rng(123)
    for _ in range(100):
        a, _ = synth.draw_drive(rng)
        vs = a * np.sin(G)
        out = autorange.judge(synth.board_capture(vs, np.zeros_like(vs), ACT[100000.0], 1000.0, a, rng),
                              {"verdict": "FAULTY", "confidence": 1.0})
        assert (out["verdict"], out["range"]) == ("FAULTY", "open"), out["reason"]


def test_lost_rows_do_not_pull_the_lock_in():
    # a 0.1 uF capture with 14 lost rows read 1 % low with the plain mean(x * exp(-j phase))
    import eval_real
    row = next(r for r in eval_real.load_labels() if r["file"] == "2026-11-27_1k_C100n.txt")
    raw = eval_real.raw_for(row, cycles=32)
    keep = np.ones(len(raw["v"]), bool)
    keep[300:315] = False                                  # 15 rows lost in one USB packet
    cut = {k: (v[keep] if isinstance(v, np.ndarray) and v.shape == keep.shape else v) for k, v in raw.items()}
    assert abs(autorange.lockin_z(cut) / autorange.lockin_z(raw) - 1) < 1e-3


def test_a_burst_that_dropped_samples_is_taken_again():
    def script(cmd, k):
        flags = "ovf=1 resyncs=0 timeouts=0" if k == 1 else "ovf=0 resyncs=0 timeouts=0"
        return [(0.05, _ok("f 1000") + _ok("n 32") + (f"# drive_freq_hz=1000.0000 burst_cycles=32\n"
                 f"0,0,0.0000,{111 * k},0\n# burst=1 lines=1 cycles=32 {flags}\n").encode())]
    board = _TimedBoard(script)
    lines = autorange.capture(board, 1000.0, log=lambda m: None)
    assert "0,0,0.0000,222,0" in lines and len(board.writes) == 2
    assert autorange.burst_flags(["# burst=3 lines=1600 cycles=32 ovf=0 resyncs=2 timeouts=0"]) == {"resyncs": 2.0}


def test_three_bursts_that_dropped_samples_are_not_kept():
    # 2026-12-10 review: the third was returned (with a log line) and judged; its phase labels are off
    def script(cmd, k):
        return [(0.05, _ok("f 1000") + _ok("n 32") + (f"# drive_freq_hz=1000.0000 burst_cycles=32\n"
                 f"0,0,0.0000,{111 * k},0\n# burst=1 lines=1 cycles=32 ovf=1 resyncs=0 timeouts=0\n").encode())]
    board = _TimedBoard(script)
    with pytest.raises(RuntimeError, match="3 bursts in a row dropped samples"):
        autorange.capture(board, 1000.0, log=lambda m: None)
    assert len(board.writes) == 3


@pytest.fixture(scope="module")
def models():
    # a fresh checkout (CI) has no vi_ml/models, and this file runs before the ones that train
    # (2026-12-10 review: main's verify() raised FileNotFoundError there)
    import os
    import train
    if not os.path.exists(os.path.join(train.MODEL_DIR, "health_rf.joblib")):
        train.main(save=True, verbose=False)
    verify._CACHE.clear()


@pytest.mark.parametrize("typed", ["1022", "1000"])
def test_main_on_a_faked_board(tmp_path, monkeypatch, models, typed):
    # `auto` end to end (find_port -> board_flow -> auto_flow -> judge -> log) with the board faked:
    # every burst is the real 1k resistor capture, the jumper on Rr 1k. `rr 1k` typed on the board
    # page arrives as --rr 1000: the 1k position, analysed as the 1022 ohm it is
    import os
    import serial
    import reader
    caps = os.path.join(os.path.dirname(__file__), "..", "hardware", "captures")
    burst = open(os.path.join(caps, "2026-11-27_mf1k_R1k.txt"), "rb").read()

    class Board(_FakeBoard):
        def __init__(self, *a, **k):
            super().__init__(b"", burst)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(serial, "Serial", Board)
    monkeypatch.setattr(reader, "reset_board", lambda ser: None)
    for name in ("LAST", "LOG", "SETTINGS"):
        monkeypatch.setattr(autorange, name, str(tmp_path / name))
    zero = os.path.join(caps, "2026-11-27_mf1k_zero_ref_noDUT.txt")
    assert autorange.main(["--port", "fake", "--rr", typed, "--zero", zero]) == 0
    log = (tmp_path / "LOG").read_text()
    assert "1000 Hz, Rr 1022 ohm" in log and "=> GOOD (ok)" in log
    assert (tmp_path / "LAST").read_text().count("# burst=") == 1
    assert autorange.load_rr(str(tmp_path / "SETTINGS"), default=None) == 1022.0     # where it left the jumper


def test_a_typed_position_means_its_value_in_circuit():
    # `rr 10k` on the board page is the 10k position, 10290 ohm. Nothing in a capture shows Rr, so the
    # 2.9 % between the two would go into every value read, past the +-1.5 % the tester claims
    assert [autorange.snap_rr(r) for r in (220, 1000, 1e4, 1e5)] == list(autorange.DEFAULT_RR_VALUES)
    assert autorange.snap_rr(1022.0) == 1022.0 and autorange.snap_rr(217.6) == 217.6
    assert autorange.snap_rr(1500.0) == 1500.0 and autorange.snap_rr(47e3) == 47e3   # no position near
    assert autorange.snap_rr(1000.0, values=(990.0, 10e3)) == 990.0


def test_the_rr_position_is_kept_with_the_other_settings(tmp_path):
    path = tmp_path / "tools" / "board_settings.json"
    assert autorange.load_rr(str(path)) == 1022.0                    # nothing recorded: the 1k position
    autorange.save_rr(101300.0, str(path))                            # makes the folder and the file
    assert autorange.load_rr(str(path)) == 101300.0
    path.write_text('{"mode": "frontend", "rr": 1022.0, "cycles": 16}')
    autorange.save_rr(217.6, str(path))
    assert json.loads(path.read_text()) == {"mode": "frontend", "rr": 217.6, "cycles": 16}
    path.write_text("not json")
    assert autorange.load_rr(str(path)) == 1022.0


class _NoReopenPort:
    """A port that opens once, then fails to open again: the USB hiccup after a jumper move."""
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass


def test_a_jumper_move_is_recorded_before_anything_can_fail(tmp_path, monkeypatch):
    # 2026-12-10 review: the owner moved the jumper, the next capture failed, and the old position
    # stayed recorded. Rr cancels out of the reading (I*Rr/A = V_B/A), so the next part read a
    # 100 kohm resistor as 1 kohm, GOOD, with no error, and a probe that looked clean at Rr 1k.
    import serial
    import reader
    import heldout
    settings = tmp_path / "board_settings.json"
    settings.write_text('{"mode": "frontend", "rr": 1022.0}')
    started = []

    def flow(capture_at, rr_now, actual, move_to, log=print):
        started.append(rr_now)
        move_to(101300.0, rr_now)                                    # moved; then the port won't reopen

    def reopen(ser, **kw):
        raise serial.SerialException("port gone")

    monkeypatch.setattr(serial, "Serial", _NoReopenPort)
    monkeypatch.setattr(reader, "reset_board", lambda ser: None)
    monkeypatch.setattr(autorange, "auto_flow", flow)
    monkeypatch.setattr(autorange, "reopen", reopen)
    measure = heldout.board_measure("fake", dict(zip(synth.RR_OPTIONS, autorange.DEFAULT_RR_VALUES)), None,
                                    settings_path=str(settings), ask=lambda prompt: "")
    for _ in range(2):
        with pytest.raises(serial.SerialException):
            measure()
    assert json.loads(settings.read_text()) == {"mode": "frontend", "rr": 101300.0}
    assert started == [1022.0, 101300.0]                              # the next part starts where it is
