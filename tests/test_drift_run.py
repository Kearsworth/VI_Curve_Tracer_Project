"""hardware/drift_run.py: node B at rest on real captures, with and without the GPIO32 correction."""
import os

import numpy as np
import pytest

import drift_run
import eval_real
import reader

CAP = eval_real.CAPTURES


def lines_of(name):
    with open(os.path.join(CAP, name)) as fh:
        return fh.read().splitlines()


@pytest.fixture(scope="module")
def zero_1127():
    return reader.zero_cal(reader.load_capture(os.path.join(CAP, "2026-11-27_mf1k_zero_ref_noDUT.txt")))


def test_led_at_rest_reads_zero_after_the_correction(zero_1127):
    row = drift_run.burst_stats(lines_of("2026-11-27_mf1k_LED_fwd_ref.txt"), 1022.0, zero_1127)
    assert row["ref_drift"] == pytest.approx(1.5, abs=0.05)          # as labels.csv notes
    assert abs(row["rest_mv"]) < 5                                    # LED off: node B is 0 V
    # the correction subtracts the reference's move: 1.5 counts at the pin is ~14 mV at node B
    assert row["rest_uncorrected_mv"] - row["rest_mv"] == pytest.approx(
        1.5 * 3.3 / 4095 / reader.FrontEnd.case1().gain_of("b") * 1000, rel=0.02)


def test_correction_holds_across_days(zero_1127):
    # the 1 nF board's zero capture (2026-12-01) against the 2026-11-27 zero-cal: 4 days, C5/C6 changed
    row = drift_run.burst_stats(lines_of("2026-12-01_mf1k_zero_ref_noDUT_1nF.txt"), 1022.0, zero_1127)
    assert abs(row["rest_mv"]) < drift_run.LIMIT_MV < abs(row["rest_uncorrected_mv"])


def test_a_burst_without_a_reverse_half_is_refused():
    # nothing below -0.5 V across the part: the drive is off, or the part conducts both ways
    with pytest.raises(ValueError, match="reversed"):
        drift_run.node_b_at_rest({"v": np.full(100, 0.1), "i": np.zeros(100), "Rr": 1022.0})


def test_summary_pass_and_fail():
    ok = [{"rest_mv": 3.0, "rest_uncorrected_mv": 40.0, "verdict": "GOOD"}] * 3
    assert drift_run.summary(ok)[1]
    assert not drift_run.summary(ok + [{"rest_mv": 30.0, "rest_uncorrected_mv": 60.0, "verdict": "GOOD"}])[1]
    assert not drift_run.summary(ok + [{"rest_mv": 1.0, "rest_uncorrected_mv": 9.0, "verdict": "FAULTY"}])[1]
    # the part is a good LED: the same wrong answer every time is a fail (2026-12-10 review), and so is REVIEW
    assert not drift_run.summary([{"rest_mv": 2.0, "rest_uncorrected_mv": 30.0, "verdict": "FAULTY"}] * 5)[1]
    assert not drift_run.summary(ok + [{"rest_mv": 1.0, "rest_uncorrected_mv": 9.0, "verdict": "REVIEW"}])[1]
    assert drift_run.summary([{"rest_mv": 2.0, "rest_uncorrected_mv": 30.0, "verdict": ""}] * 5)[1]   # --no-verify


# --- the live loop, with the board faked: every kept read returns the LED capture -------------

ZERO_1127 = os.path.join(CAP, "2026-11-27_mf1k_zero_ref_noDUT.txt")


class FakeSerial:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass

    def reset_input_buffer(self):
        pass


def run_live(tmp_path, monkeypatch, minutes, bad_bursts, dropped=()):
    """main() on a fake board; the kept read of each burst in `bad_bursts` (1-based) times out, and
    each one in `dropped` reports a DMA overflow on its `# burst=` line."""
    import serial
    led = lines_of("2026-11-27_mf1k_LED_fwd_ref.txt")
    led_ovf = [ln.replace("ovf=0", "ovf=1") if ln.startswith("# burst=") else ln for ln in led]
    calls = {"n": 0}

    def read_burst(ser, hz, timeout, command=None):
        calls["n"] += 1                        # two reads per burst: dropped, then kept
        if calls["n"] % 2 == 0 and calls["n"] // 2 in bad_bursts:
            raise TimeoutError("no 1000 Hz burst within 10 s")
        return led_ovf if calls["n"] % 2 == 0 and calls["n"] // 2 in dropped else led

    monkeypatch.setattr(serial, "Serial", FakeSerial)
    monkeypatch.setattr(reader, "reset_board", lambda ser: None)
    monkeypatch.setattr(drift_run.autorange, "capture", lambda ser, hz, log=None: led)
    monkeypatch.setattr(drift_run.autorange, "reopen", lambda ser, **kw: None)
    monkeypatch.setattr(drift_run.autorange, "read_burst", read_burst)
    monkeypatch.setattr(drift_run.autorange, "LOG", str(tmp_path / "board.log"))
    monkeypatch.setattr(drift_run, "DRIFTS", str(tmp_path / "drift"))
    code = drift_run.main(["--minutes", str(minutes), "--every", "0", "--port", "fake", "--rr", "1022",
                           "--zero", ZERO_1127, "--no-verify"])
    log = (tmp_path / "board.log").read_text() if (tmp_path / "board.log").exists() else ""
    folders = list((tmp_path / "drift").iterdir())
    return code, log, sorted(os.listdir(folders[0])) if folders else []


def test_live_loop_skips_one_bad_burst(tmp_path, monkeypatch):
    code, log, files = run_live(tmp_path, monkeypatch, 10, {4})
    assert "burst 4 skipped" in log and "9 bursts (1 skipped)" in log and "PASS" in log
    assert code == 0 and len(files) == 9 and "burst_004.txt" not in files


def test_a_burst_that_dropped_samples_is_skipped(tmp_path, monkeypatch):
    # 2026-12-10 review: its phase labels are off after the drop, and the loop kept it
    code, log, files = run_live(tmp_path, monkeypatch, 10, set(), dropped={5})
    assert "burst 5 skipped: dropped samples (ovf=1)" in log and "9 bursts (1 skipped)" in log
    assert code == 0 and "burst_005.txt" not in files


def test_live_loop_stops_after_three_bad_bursts_in_a_row(tmp_path, monkeypatch):
    code, log, files = run_live(tmp_path, monkeypatch, 10, {2, 3, 4})
    assert "3 bursts in a row failed: stopped" in log and "1 bursts (3 skipped)" in log
    assert code == 1 and files == ["burst_001.txt"]


def test_live_loop_stops_at_once_when_the_first_burst_fails(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="first burst failed"):
        run_live(tmp_path, monkeypatch, 10, {1})
