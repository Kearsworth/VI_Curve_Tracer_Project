"""hardware/same_pin.py: the both-pins-on-one-divider test recovers R, and A-B-A cancels a drive drift."""
import os

import numpy as np
import pytest

import reader
import same_pin

RR, R_TRUE, F = 1022.0, 988.0, 333.333
LSB = 3.3 / 4095


def burst_text(amp_counts, angle, seed, cycles=16, n=50, trapezoid=0.99, pin35_gain=0.997):
    """A same-pin burst: both columns read one divider output of amp_counts (at an ideal pin).
    GPIO34 carries the firmware's trapezoid scale and GPIO35 its own gain; both must cancel."""
    rng = np.random.default_rng(seed)
    lines = [f"# drive_freq_hz={F:.3f} decim=3 vi_align=trapezoid adc_us_per_conv=10",
             "index,t_us,phase_rad,adc_v_counts,adc_i_counts"]
    for k in range(cycles * n + 7):                       # a part cycle at the end, like a real burst
        ph = 2 * np.pi * (k % n) / n
        s = np.sin(ph + angle)
        a = 1900 + trapezoid * amp_counts * s + rng.normal(0, 1)
        b = 1880 + pin35_gain * amp_counts * s + rng.normal(0, 1)
        lines.append(f"{k},{k * 60},{ph:.4f},{int(round(a))},{int(round(b))}")
    return "\n".join(lines) + "\n"


def write_run(root, stamp, state, amp_counts, t0, bursts=5):
    folder = root / f"{stamp}_samepin_{state}"
    folder.mkdir()
    for k in range(bursts):
        path = folder / f"333.3Hz_{k + 1}.txt"
        path.write_text(burst_text(amp_counts, 0.3, seed=int(t0) + k))
        os.utime(path, (t0 + k, t0 + k))
    return str(folder)


def node_counts(drive):
    """Pin amplitudes (counts) for P1 and P2 at drive amplitude `drive` (V at node A)."""
    fe = reader.FrontEnd.case1()
    vb = drive * RR / (R_TRUE + RR)
    return drive * fe.gain_of("a") / LSB, vb * fe.gain_of("b") / LSB


def test_aba_recovers_r_through_a_drifting_drive(tmp_path):
    # the drive grows 0.3 % over the three runs: P1 at t=0, P2 at t=100, P1 at t=200
    drive = lambda t: 4.66 * (1 + 0.003 * t / 200)
    p1a, _ = node_counts(drive(0))
    _, p2 = node_counts(drive(100))
    p1b, _ = node_counts(drive(200))
    folders = [write_run(tmp_path, "2026-12-10_100000", "P1", p1a, 0),
               write_run(tmp_path, "2026-12-10_100140", "P2", p2, 100),
               write_run(tmp_path, "2026-12-10_100320", "P1", p1b, 200)]
    row = same_pin.same_pin_z(same_pin.load_runs(folders), RR)[333.3]
    assert row["bracketed"] and row["n1"] == 10 and row["n2"] == 5
    assert row["p1_drift"]["p35"] == pytest.approx(0.003, abs=3e-4)        # the drive's drift shows
    for pin in ("p35", "p34"):
        assert row[pin].mean() == pytest.approx(R_TRUE, rel=6e-4)             # within 0.06 %
        # the P1 runs' error is in the ±: more than the scatter of the five P2 bursts alone
        assert row["se"][pin] > row[pin].std(ddof=1) / np.sqrt(5)


def _aba(tmp_path):
    p1, p2 = node_counts(4.66)
    return same_pin.load_runs([write_run(tmp_path, "2026-12-10_100000", "P1", p1, 0),
                               write_run(tmp_path, "2026-12-10_100140", "P2", p2, 100),
                               write_run(tmp_path, "2026-12-10_100320", "P1", p1, 200)])


def test_every_p1_burst_counts(tmp_path):
    # 2026-12-10 review: interpolating burst by burst used only the last P1 burst before the P2 run
    # and the first one after it; the other eight could be anything
    runs = _aba(tmp_path)
    z0 = same_pin.same_pin_z(runs, RR)[333.3]["p35"].mean()
    p1 = [r for r in runs if r["state"] == "P1"]
    changed = [dict(r, p35=r["p35"] * 1.01) if r is p1[0] else r for r in runs]   # the first P1 burst only
    # +1 % on one burst of five: its run's mean +0.2 %, weight ~1/2 at the P2 bursts, x (R + Rr)/R on R
    want = 0.01 / 5 * 0.5 * (R_TRUE + RR) / R_TRUE
    assert same_pin.same_pin_z(changed, RR)[333.3]["p35"].mean() / z0 - 1 == pytest.approx(want, rel=0.05)


def test_a_moved_phase_origin_changes_nothing(tmp_path):
    # 2026-12-10 review: the labels' origin moves ~2° between bursts; with phasors that read +0.1 %
    runs = _aba(tmp_path)
    turned = [dict(r, p35=r["p35"] * np.exp(1j * np.radians(3))) if r["state"] == "P2" else r for r in runs]
    assert same_pin.same_pin_z(turned, RR)[333.3]["p35"].mean() == pytest.approx(
        same_pin.same_pin_z(runs, RR)[333.3]["p35"].mean(), rel=1e-12)


def test_without_a_second_p1_run_the_drift_shows(tmp_path):
    drive = lambda t: 4.66 * (1 + 0.003 * t / 200)
    p1a, _ = node_counts(drive(0))
    _, p2 = node_counts(drive(100))
    folders = [write_run(tmp_path, "2026-12-10_100000", "P1", p1a, 0),
               write_run(tmp_path, "2026-12-10_100140", "P2", p2, 100)]
    row = same_pin.same_pin_z(same_pin.load_runs(folders), RR)[333.3]
    assert not row["bracketed"] and row["p1_drift"] is None
    # 0.15 % more drive at P2 reads as a 0.15 % larger node ratio, i.e. about -0.3 % on R
    assert row["p35"].mean() / R_TRUE - 1 == pytest.approx(-0.0031, abs=0.0008)


def test_folder_name_must_say_the_state(tmp_path):
    bad = tmp_path / "2026-12-10_100000_R988"
    bad.mkdir()
    with pytest.raises(ValueError, match="samepin"):
        same_pin.load_runs([str(bad)])
