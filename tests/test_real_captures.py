"""Real Case 1 captures (hardware/captures/labels.csv): the reader -> calibrate -> features path
and the trained model must keep getting them right. Add new labelled captures to labels.csv."""
import os

import numpy as np
import pytest

import calibrate
import eval_real
import features
import synth

ROWS = eval_real.load_labels()
SCORED = [r for r in ROWS if r["health"] in ("good", "faulty")]
BY_FILE = {r["file"]: r for r in ROWS}


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r["file"])
def test_real_capture_flows_through_the_pipeline(row):
    raw = eval_real.raw_for(row)
    sig = calibrate.calibrate(raw)
    assert sig.shape == (calibrate.N_POINTS, 2) and np.isfinite(sig).all()
    assert np.isfinite(features.extract(sig)).all()
    lo, hi = synth.HW["A_range"]
    assert lo < raw["A"] < hi                         # inside synth's drive-amplitude range (4.3-5.0 V)


def test_real_resistor_and_capacitor_values():
    r988 = eval_real.lockin_z(eval_real.raw_for(BY_FILE["2026-11-27_1k_R988.txt"]))
    assert abs(r988) == pytest.approx(988.0, rel=0.01)          # multimeter value
    zc = eval_real.lockin_z(eval_real.raw_for(BY_FILE["2026-11-27_1k_C100n.txt"]))
    assert -1 / (2 * np.pi * 1000.0 * zc.imag) == pytest.approx(100e-9, rel=0.05)


@pytest.fixture(scope="module")
def verify_mod():
    import train
    import verify
    if not os.path.exists(os.path.join(train.MODEL_DIR, "health_rf.joblib")):
        train.main(save=True, verbose=False)
    verify._CACHE.clear()                              # load whatever is on disk now
    return verify


@pytest.mark.parametrize("row", SCORED, ids=lambda r: r["file"])
def test_model_verdict_on_real_capture(verify_mod, row):
    expect = "GOOD" if row["health"] == "good" else "FAULTY"
    assert verify_mod.verify(eval_real.raw_for(row))["verdict"] == expect


def test_wilson_interval():
    lo, hi = eval_real.wilson(5, 10)
    assert (lo, hi) == pytest.approx((0.2366, 0.7634), abs=1e-4)      # the textbook example
    assert eval_real.wilson(20, 20)[0] == pytest.approx(0.8389, abs=1e-4)
    assert eval_real.wilson(0, 0) == (0.0, 1.0)


def test_eval_real_reads_another_capture_folder(verify_mod, tmp_path, capsys):
    # a held-out set lives in its own folder with its own labels.csv (docs/PLAN.md section 8)
    import csv
    import shutil
    picked = [BY_FILE["2026-11-27_1k_R988.txt"], next(r for r in SCORED if r["health"] == "faulty")]
    zeros = {r["zero_cal"] for r in picked if r["zero_cal"]}
    for name in [r["file"] for r in picked] + sorted(zeros):
        shutil.copy(os.path.join(eval_real.CAPTURES, name), tmp_path / name)
    with open(tmp_path / "labels.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(picked[0]))
        w.writeheader()
        w.writerows(picked)
    assert eval_real.main(["--captures", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "2/2 verdicts correct" in out and "all 2/2" in out
