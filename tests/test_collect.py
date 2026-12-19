"""hardware/collect.py: labels follow synth's limits, the zero-cal labels.csv names is the one in use,
and a capture is the burst the board sent after the command. No hardware needed."""
import csv
import os

import pytest

import collect
import synth

CAPTURES = os.path.join(os.path.dirname(__file__), "..", "hardware", "captures")


def _plan(name):
    return {it["slug"]: it for it in collect.plans()[name]}


def test_capacitor_fault_labels_follow_synth():
    # synth: leak Rleak/X_C 1.25-8.3 (tan delta >= 12 %), good tan delta <= 8 %; the ESR text said 0.06
    leak, esr = _plan("leak"), _plan("esr")
    assert [leak[s]["health"] for s in ("C100n_par_4.7k", "C100n_par_10k", "C100n_par_20k", "C100n_par_47k")] \
        == ["faulty", "faulty", "faulty", "boundary"]
    assert [esr[s]["health"] for s in ("C100n_ser_47", "C100n_ser_100", "C100n_ser_150")] \
        == ["boundary", "boundary", "faulty"]
    assert f"good <= {synth.GOOD_C_DF_MAX:g}" in esr["C100n_ser_150"]["reference"]
    assert f"1.25-{1 / synth.FAULT_C_DF_MIN:.1f}" in leak["C100n_par_20k"]["reference"]


def test_plans_agree_with_the_labels_collect_wrote():
    # the 2026-11-27 batches: the new limits change no label already in labels.csv
    by_slug = {s: it for name in ("esr", "leak", "degraded", "led") for s, it in _plan(name).items()}
    with open(os.path.join(CAPTURES, "labels.csv")) as fh:
        rows = [r for r in csv.DictReader(fh) if r["notes"].startswith("collect.py")]
    checked = 0
    for r in rows:
        slug = r["file"].removeprefix("2026-11-27_mf1k_").removesuffix(".txt")
        if slug in by_slug:
            assert r["health"] == by_slug[slug]["health"], r["file"]
            checked += 1
    assert checked == 16              # 5 ESR, 4 leak, 4 diode, 3 LED


def test_zero_cal_copy_is_found_or_named(tmp_path):
    zero = tmp_path / "zero_capture.txt"
    zero.write_text("# drive_freq_hz=1000\n1,2,3,4,5\n")
    out = tmp_path / "out"
    out.mkdir()
    assert collect.zero_copy(str(zero), str(out), "2026-12-10") == ("2026-12-10_mf1k_zero_ref_noDUT.txt", True)
    (out / "2026-12-10_mf1k_zero_ref_noDUT.txt").write_text("another zero\n")          # name taken, other data
    assert collect.zero_copy(str(zero), str(out), "2026-12-10") == ("2026-12-10_mf1k_zero_ref_noDUT_2.txt", True)
    (out / "2026-12-01_mf1k_zero_ref_noDUT_1nF.txt").write_bytes(zero.read_bytes())   # the same file, older name
    assert collect.zero_copy(str(zero), str(out), "2026-12-10") == ("2026-12-01_mf1k_zero_ref_noDUT_1nF.txt", False)


class _Board:
    """Holds an old burst from before the command; answers each command line, then sends a new one."""

    def __init__(self):
        self.buf, self.writes = bytearray(self._burst(111)), []

    @staticmethod
    def _burst(counts):
        return (f"# drive_freq_hz=1000.0000 burst_cycles=32\n0,0,0.0000,{counts},{counts}\n"
                f"# burst=1 lines=1 cycles=32 ovf=0 resyncs=0 timeouts=0\n").encode()

    @property
    def in_waiting(self):
        return len(self.buf)

    def read(self, n):
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def reset_input_buffer(self):
        pass                       # the old burst arrives after the flush, as it can on a real port

    def write(self, data):
        self.writes.append(data)
        for cmd in data.decode().split("\n"):
            if cmd:
                self.buf += f"# ok cmd='{cmd}' freq_hz=1000.0000 decim=1 burst_cycles=32\n".encode()
        self.buf += self._burst(222)


def test_capture_is_the_burst_after_the_command():
    board = _Board()
    lines = collect.capture_one(board)
    assert "0,0,0.0000,222,222" in lines and "0,0,0.0000,111,111" not in lines
    assert b"f 1000" in board.writes[0] and b"n 32" in board.writes[0]
