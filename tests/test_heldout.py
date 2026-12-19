"""hardware/heldout.py: the freeze records what makes the tester's answer and notices a change, the
plan is checked before measuring, collect redoes from the value only and labels what it keeps, and
score counts the way docs/PLAN.md section 8 says. No hardware needed."""
import csv
import os
import shutil

import joblib
import pytest

import features
import heldout
import verify

CAPTURES = os.path.join(os.path.dirname(__file__), "..", "hardware", "captures")
R1K = os.path.join(CAPTURES, "2026-11-27_mf1k_R1k.txt")              # 988 ohm, 1 kHz, Rr 1022
ZERO = os.path.join(CAPTURES, "2026-11-27_mf1k_zero_ref_noDUT.txt")   # with the GPIO32 reference
PLAN_HEAD = ",".join(heldout.PLAN_COLUMNS)


def _fake_models(folder, extractor=None):
    os.makedirs(folder, exist_ok=True)
    for name in heldout.MODEL_FILES[:-1]:
        joblib.dump({"model": name}, os.path.join(folder, name))
    joblib.dump({"extractor": extractor or features.extractor_id()}, os.path.join(folder, "meta.joblib"))
    return folder


def _code_copy(root):
    for rel in heldout.CODE + heldout.TRAIN_CODE:
        os.makedirs(os.path.join(root, os.path.dirname(rel)), exist_ok=True)
        shutil.copy2(os.path.join(heldout.ROOT, rel), os.path.join(root, rel))
    return root


def test_freeze_records_the_tester_and_check_sees_changes(tmp_path, monkeypatch):
    root, out = _code_copy(str(tmp_path / "repo")), str(tmp_path / "model")
    man = heldout.freeze(model_src=_fake_models(str(tmp_path / "src")), out=out, root=root)
    assert set(man["models"]) == set(heldout.MODEL_FILES) and man["extractor"] == features.extractor_id()
    assert man["tester"]["REVIEW_BAND"] == list(verify.REVIEW_BAND) and man["tester"]["OPEN_OHM"] == 10e6
    assert heldout.check(out, root=root) == []
    with pytest.raises(SystemExit, match="frozen already"):
        heldout.freeze(model_src=str(tmp_path / "src"), out=out, root=root)

    with open(os.path.join(root, "vi_ml", "train.py"), "a") as fh:     # made the models: recorded only
        fh.write("\n# later\n")
    assert heldout.check(out, root=root) == []
    for rel in ("hardware/autorange.py", "hardware/eval_real.py",          # score rebuilds raw with eval_real
                "firmware/esp32/case1/case1_frontend_mf/case1_frontend_mf.ino"):
        with open(os.path.join(root, rel), "a") as fh:
            fh.write("\n// later\n")
    monkeypatch.setattr(verify, "REVIEW_BAND", (0.2, 0.8))
    joblib.dump({"model": "retrained"}, os.path.join(out, "health_rf.joblib"))
    diffs = "\n".join(heldout.check(out, root=root))
    assert "hardware/autorange.py differs" in diffs and "hardware/eval_real.py differs" in diffs
    assert "case1_frontend_mf.ino differs" in diffs
    assert "REVIEW_BAND = [0.2, 0.8] (frozen [0.3, 0.7])" in diffs
    assert "health_rf.joblib is changed" in diffs


def test_freeze_refuses_models_of_other_features(tmp_path):
    src = _fake_models(str(tmp_path / "src"), extractor="old")
    with pytest.raises(SystemExit, match="retrain first"):
        heldout.freeze(model_src=src, out=str(tmp_path / "model"), root=_code_copy(str(tmp_path / "repo")))


def test_plan_is_checked_before_measuring(tmp_path):
    good = tmp_path / "good.csv"
    good.write_text(PLAN_HEAD + "\n"
                    "R-01,R,good,,1 kohm 1 %,from the kit,yes,\n"
                    "C-01,C,faulty,esr,100 nF + 220 ohm,series,no,ESR/X_C 0.14\n"
                    "C-02,C,boundary,esr,100 nF + 47 ohm,series,yes,DF 3 %\n")
    assert [r["id"] for r in heldout.load_plan(str(good))] == ["R-01", "C-01", "C-02"]
    bad = tmp_path / "bad.csv"
    bad.write_text(PLAN_HEAD + "\n"
                   "R-01,R,good,open,1 kohm,,yes,\n"
                   "R-01,X,good,,1 kohm,,yes,\n"
                   "C-01,C,faulty,shorted_turns,100 nF,,no,\n"
                   "D-01,D,good,,1N4148,,maybe,\n")
    with pytest.raises(SystemExit) as e:
        heldout.load_plan(str(bad))
    msg = str(e.value)
    for text in ("line 2: a good part has no fault", "line 3: id 'R-01' is empty or used twice",
                 "line 3: component 'X'", "line 4: fault 'shorted_turns' is not one of synth's for C",
                 "line 5: in_dev 'maybe'"):
        assert text in msg


def test_the_owner_sees_the_value_not_the_verdict():
    text = heldout.value_text(dict(f_hz=1000.0, rr=1022.0, z=complex(988, 3), nonlinear=False))
    assert text == "1000 Hz, Rr 1022 ohm: |Z| 988 ohm, R = 988.0 ohm"
    assert "nonlinear" in heldout.value_text(dict(f_hz=1000.0, rr=1022.0, z=complex(300, 0), nonlinear=True))


def _measure():
    lines = open(R1K).read().splitlines()
    return lambda: dict(lines=lines, f_hz=1000.0, rr=1022.0, z=complex(988, 0), nonlinear=False)


def _scripted(*keys):
    keys = list(keys)

    def ask(prompt):
        return keys.pop(0)
    return ask, keys


PLAN_ROWS = [dict(id="R-01", component="R", health="good", fault="", reference="1 kohm", build="R 1k",
                  in_dev="yes", notes=""),
             dict(id="R-02", component="R", health="good", fault="", reference="1 kohm", build="R 1k",
                  in_dev="no", notes="")]


@pytest.fixture(scope="module")
def models():
    import train
    if not os.path.exists(os.path.join(train.MODEL_DIR, "health_rf.joblib")):
        train.main(save=True, verbose=False)
    return train.MODEL_DIR


def test_collect_redoes_from_the_value_and_labels_what_it_keeps(tmp_path, models):
    folder = str(tmp_path / "heldout")
    # R-01: plug in, redo once (a loose lead), keep; R-02: skipped
    ask, left = _scripted("", "r", "maybe", "", "s")
    n = heldout.collect(PLAN_ROWS, _measure(), folder, ZERO, ask=ask, log=lambda m: None, today="2026-12-20")
    assert n == 1 and left == []
    rows = heldout.load_labels(folder)
    assert [r["health"] for r in rows] == ["zero", "good"]
    zero, part = rows
    assert zero["file"] == "2026-12-20_mf1k_zero_ref_noDUT.txt" and "ref 1915.15" in zero["notes"]
    assert part["file"] == "2026-12-20_R-01.txt" and part["zero_cal"] == zero["file"]
    assert (part["part"], part["take"], part["rr_ohm"], part["drive_hz"]) == ("R-01", "1", "1022", "1000")
    assert os.listdir(os.path.join(folder, "discarded")) == ["2026-12-20_R-01_take1.txt"]

    ask, left = _scripted("", "")          # again: R-01 is done, R-02 is captured now
    assert heldout.collect(PLAN_ROWS, _measure(), folder, ZERO, ask=ask, log=lambda m: None,
                           today="2026-12-21") == 1
    assert [r["part"] for r in heldout.load_labels(folder)][1:] == ["R-01", "R-02"]
    assert sum("zero" in f for f in os.listdir(folder)) == 1           # the same zero-cal, copied once

    said = []                              # a repeat of R-01 is fine; R-03 has no take 1 to sit beside
    plan3 = PLAN_ROWS + [dict(PLAN_ROWS[0], id="R-03")]
    ask, left = _scripted("", "", "", "")          # R-01 and R-02: plug in, keep
    assert heldout.collect(plan3, _measure(), folder, ZERO, take=2, ask=ask, log=said.append,
                           today="2026-12-22") == 2
    assert any("R-03: no take 1 yet" in m for m in said)
    assert [r["take"] for r in heldout.load_labels(folder) if r["part"] == "R-01"] == ["1", "2"]

    band, model_dir = verify.REVIEW_BAND, verify.MODEL_DIR
    results = heldout.score_rows(folder, {p["id"]: p for p in PLAN_ROWS}, models)
    assert (verify.REVIEW_BAND, verify.MODEL_DIR) == (band, model_dir)
    assert [(r["part"], r["take"], r["0.3-0.7"], r["none"]) for r in results] == [
        ("R-01", 1, "GOOD", "GOOD"), ("R-02", 1, "GOOD", "GOOD"), ("R-01", 2, "GOOD", "GOOD"), ("R-02", 2, "GOOD", "GOOD")]

    # eval_real scores another way (vi_ml/models, every take, the model alone): it refuses this folder
    import eval_real
    with pytest.raises(SystemExit, match="held-out set"):
        eval_real.main(["--captures", folder])


def test_mcnemar_exact():
    assert heldout.mcnemar_exact(0, 0) == 1.0
    assert heldout.mcnemar_exact(0, 5) == pytest.approx(0.0625)
    assert heldout.mcnemar_exact(1, 9) == pytest.approx(22 / 1024)
    assert heldout.mcnemar_exact(9, 1) == heldout.mcnemar_exact(1, 9)


def _res(part, health, answers, take=1, comp="R", in_dev="yes", hz=1000.0):
    a, b, c = answers
    return {"part": part, "take": take, "file": f"{part}_take{take}.txt", "component": comp, "health": health,
            "fault": "", "drive_hz": hz, "in_dev": in_dev, "p_faulty": 0.35, "0.3-0.7": a, "0.2-0.8": b,
            "none": c, "type": comp}


def test_report_counts_first_takes_and_keeps_review_apart():
    results = [_res("R-01", "good", ("GOOD",) * 3), _res("R-01", "good", ("FAULTY",) * 3, take=2),
               _res("R-02", "good", ("REVIEW", "REVIEW", "GOOD"), in_dev="no"),
               _res("C-01", "faulty", ("FAULTY",) * 3, comp="C", hz=333.3),
               _res("C-02", "faulty", ("GOOD",) * 3, comp="C", in_dev="no"),
               _res("D-01", "faulty", ("OUT_OF_RANGE",) * 3, comp="D"),
               _res("B-01", "boundary", ("GOOD",) * 3, comp="C")]
    plan = [{"id": i} for i in ("R-01", "R-02", "C-01", "C-02", "D-01", "B-01", "X-09")]
    text = heldout.report(results, plan, [], {"frozen": "2026-12-15T10:00:00", "git": {"head": "abc", "changed": []}})
    assert "| all | 5 | 2 | 1 | 1 | 1 | 2/5" in text                   # right, wrong, REVIEW, OUT_OF_RANGE
    assert "| good | 2 | 1 | 0 | 1 | 0 |" in text and "| faulty | 3 | 1 | 1 | 0 | 1 |" in text
    assert "| C faulty | 2 | 1 | 1 | 0 | 0 | 1/2" in text and "| all faulty | 3 | 1 | 1 | 0 | 1 | 1/3" in text
    assert "Detected type on good parts called GOOD: 1/1" in text
    assert "| no band | 5 | 3 | 1 | 0 | 1 |" in text                   # R-02 decides GOOD without a band
    assert "| drive below 1 kHz | 1 | 1 |" in text
    assert "| R-01 | 2 | FAULTY | GOOD | no |" in text                  # a repeat, not added to n
    assert "| B-01 | C |" in text and "Not captured yet: X-09" in text
    assert "This checkout: the frozen tester." in text
    assert "| R-01_take2.txt | R-01 | 2 | R good | FAULTY | 0.35 | R | 1000 |" in text     # every capture listed
    assert "| C-01_take1.txt | C-01 | 1 | C faulty | FAULTY | 0.35 | C | 333.3 |" in text

    other = [dict(r, **{"0.3-0.7": "FAULTY"}) if r["part"] == "C-02" else r for r in results]
    text = heldout.report(results, plan, ["vi_ml/features.py differs"], {}, compare=other)
    assert "right only with the frozen model 0, only with the other 1; p = 1" in text
    assert "differs from the frozen tester:** vi_ml/features.py differs" in text


def test_commands_need_a_freeze_and_a_plan(tmp_path):
    with pytest.raises(SystemExit, match="not frozen yet"):
        heldout.main(["--folder", str(tmp_path), "status"])
    heldout.freeze(model_src=_fake_models(str(tmp_path / "src")), out=str(tmp_path / "model"))
    with pytest.raises(SystemExit, match="Write it before measuring"):
        heldout.main(["--folder", str(tmp_path), "status"])
    (tmp_path / "plan.csv").write_text(PLAN_HEAD + "\nR-01,R,good,,1 kohm,,yes,\n")
    assert heldout.main(["--folder", str(tmp_path), "status"]) == 0
    with open(tmp_path / "labels.csv", "w", newline="") as fh:
        csv.writer(fh).writerow(heldout.LABEL_COLUMNS)
    assert heldout.main(["--folder", str(tmp_path), "status"]) == 0


def test_score_rebuilds_the_raw_auto_used():
    # score re-reads the saved file; it must give the tester's own answer, so the raw data must be
    # the one `auto` built from the same lines (autorange.analyse)
    import numpy as np
    import autorange
    import eval_real
    import reader
    lines = open(R1K).read().splitlines()
    _, raw, _, _ = autorange.analyse(lines, 1022.0, reader.zero_cal(reader.load_capture(ZERO)))
    row = dict(file=os.path.basename(R1K), frontend="case1", zero_cal=os.path.basename(ZERO), rr_ohm="1022")
    again = eval_real.raw_for(row, cycles=None, root=CAPTURES)
    for k in ("v", "i", "phase"):
        np.testing.assert_array_equal(raw[k], again[k])
    assert (raw["A"], raw["Rr"]) == (again["A"], again["Rr"])


def test_collect_asks_where_the_jumper_is_until_it_is_one_of_the_four():
    actual = dict(zip(heldout.synth.RR_OPTIONS, heldout.autorange.DEFAULT_RR_VALUES))
    assert heldout.confirm_rr(actual, 1022.0, ask=lambda prompt: "") == 1022.0
    asked = []
    assert heldout.confirm_rr(actual, 1000.0, ask=lambda prompt: asked.append(prompt) or "") == 1022.0
    assert "1022 ohm" in asked[0]                                      # `rr 1k` typed by hand: the 1k position
    answers = iter(["1 k", "100k"])
    assert heldout.confirm_rr(actual, 1022.0, ask=lambda prompt: next(answers)) == 101300.0
