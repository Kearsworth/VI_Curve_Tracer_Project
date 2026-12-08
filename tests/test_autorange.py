"""hardware/autorange.py planning: the same (frequency, Rr) choice synth trains with, from one
1 kHz measurement. No hardware needed."""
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


def test_junk_without_a_newline_does_not_hold_the_command_back():
    # 2026-12-02: a reopened port gave ~24 kB of NULs; the answer then arrives glued to them
    board = _FakeBoard(b"\0" * 24000, _burst(222))
    lines = autorange.read_burst(board, 1000.0, timeout=3, command="\nf 1000\nn 32\n")
    assert "0,0,0.0000,222,222" in lines and len(board.writes) == 1
