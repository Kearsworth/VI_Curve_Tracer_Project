"""
heldout.py — the held-out test of docs/PLAN.md §8: freeze the tester, capture the planned parts
through the tester's own flow, score them with the frozen models. Nothing in the held-out folder
is used to tune synth or the models.

  python3 hardware/heldout.py freeze     # copy vi_ml/models + MANIFEST.json (hashes, versions, rules)
  python3 hardware/heldout.py check      # is the code here still the frozen tester?
  python3 hardware/heldout.py status     # the plan, and which parts have a capture
  python3 hardware/heldout.py collect    # measure the parts with `auto`, blind to the verdict
  python3 hardware/heldout.py collect --only C-03,L-02 --take 2    # a repeat, on another day
  python3 hardware/heldout.py score      # the report (report.md) with the frozen models
  python3 hardware/heldout.py score --compare vi_ml/models          # paired against another model

The folder (hardware/captures/heldout/):
  plan.csv    written by hand BEFORE measuring: id, component, health, fault, reference, build,
              in_dev, notes. health is good / faulty / boundary by synth's definitions (the rules
              collect.py uses), fault is synth's name (synth.FAULTS), in_dev is yes when the same
              value is in the development set (hardware/captures).
  labels.csv  one row per capture: eval_real's columns + part, take (written by collect)
  model/      the frozen models + MANIFEST.json (written by freeze; the models are ~12 MB)
  discarded/  captures redone because the part wasn't seated, kept for the record
  report.md   written by score

collect runs `auto` (autorange.board_flow, the code of the board page's `auto`) and shows only the
measured value next to the plan's reference: a part that wasn't seated is redone from the value,
never from the verdict. score counts the first take of each part; later takes are a separate
table, and REVIEW and OUT_OF_RANGE are counted apart (PLAN §8 items 4-6).
"""
import argparse
import csv
import datetime
import hashlib
import importlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "vi_ml"))
import autorange  # noqa: E402
import collect as collect_py  # noqa: E402
import eval_real  # noqa: E402
import reader  # noqa: E402
import synth  # noqa: E402
import verify  # noqa: E402

HELDOUT = os.path.join(ROOT, "hardware", "captures", "heldout")
MODELS = os.path.join(ROOT, "vi_ml", "models")
# the code that makes the tester's answer (autorange ranges with synth.tester_range; score rebuilds
# the raw data with eval_real.raw_for; the firmware makes the capture itself), and the code that
# made the models (recorded, not checked: it changes nothing once the models exist)
CODE = ("hardware/reader.py", "hardware/autorange.py", "hardware/eval_real.py", "vi_ml/calibrate.py",
        "vi_ml/features.py", "vi_ml/verify.py", "vi_ml/synth.py",
        "firmware/esp32/case1/case1_frontend_mf/case1_frontend_mf.ino")
TRAIN_CODE = ("vi_ml/train.py",)
MODEL_FILES = ("health_rf.joblib", "type_rf.joblib", "anomaly_if.joblib", "meta.joblib")
LIBS = ("numpy", "scipy", "sklearn", "joblib")
RULES = ("RATIO_LO", "RATIO_HI", "MIN_SNR", "OPEN_OHM", "SHORT_OHM", "SHORT_OF_RR", "NONLINEAR_THD",
         "NOISE_THD_FACTOR", "LINEAR_THD_MAX")
PLAN_COLUMNS = ("id", "component", "health", "fault", "reference", "build", "in_dev", "notes")
LABEL_COLUMNS = ("file", "drive_hz", "firmware", "frontend", "rr_ohm", "zero_cal", "component", "health",
                 "fault", "reference", "notes", "part", "take")
BANDS = ((0.3, 0.7), (0.2, 0.8), None)     # REVIEW bands reported; None = no band


# ---------------------------------------------------------------- freeze / check
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def lib_versions():
    return {"python": platform.python_version(),
            **{name: importlib.import_module(name).__version__ for name in LIBS}}


def tester_rules():
    """The rules of the tester's final answer that are not in the model files."""
    return {"REVIEW_BAND": list(verify.REVIEW_BAND), **{k: getattr(autorange, k) for k in RULES}}


def git_state(root=ROOT):
    def git(*a):
        try:
            return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
    changed = [ln[3:] for ln in git("status", "--porcelain", "--", "hardware", "vi_ml").splitlines()
               if ln.strip() and not ln.startswith("??")]
    return {"head": git("rev-parse", "HEAD").strip(), "changed": changed}


def freeze(model_src=MODELS, out=None, root=ROOT, force=False):
    """Copy the models and write MANIFEST.json: what makes the tester's answer, by hash."""
    import features
    import joblib
    out = out or os.path.join(HELDOUT, "model")
    manifest_path = os.path.join(out, "MANIFEST.json")
    if os.path.exists(manifest_path) and not force:
        raise SystemExit(f"{manifest_path} exists: the tester is frozen already (a second freeze is a new "
                         "model, scored on new parts: docs/PLAN.md §8 item 7; --force overwrites)")
    missing = [f for f in MODEL_FILES if not os.path.exists(os.path.join(model_src, f))]
    if missing:
        raise SystemExit(f"{model_src} lacks {', '.join(missing)}: train first (python3 vi_ml/train.py)")
    if joblib.load(os.path.join(model_src, "meta.joblib")).get("extractor") != features.extractor_id():
        raise SystemExit("the models were trained with another calibrate.py / features.py: retrain first")
    os.makedirs(out, exist_ok=True)
    for f in MODEL_FILES:
        shutil.copy2(os.path.join(model_src, f), os.path.join(out, f))
    manifest = {
        "frozen": datetime.datetime.now().isoformat(timespec="seconds"),
        "git": git_state(root),
        "extractor": features.extractor_id(),
        "models": {f: sha256(os.path.join(out, f)) for f in MODEL_FILES},
        "code": {c: sha256(os.path.join(root, c)) for c in CODE},
        "trained_with": {c: sha256(os.path.join(root, c)) for c in TRAIN_CODE},
        "libraries": lib_versions(),
        "tester": tester_rules(),
    }
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh, indent=2)
    return manifest


def check(model_dir=None, root=ROOT):
    """How this checkout differs from the frozen tester: a list of lines, empty when it doesn't."""
    import features
    model_dir = model_dir or os.path.join(HELDOUT, "model")
    with open(os.path.join(model_dir, "MANIFEST.json")) as fh:
        man = json.load(fh)
    diffs = []
    for f, h in man["models"].items():
        p = os.path.join(model_dir, f)
        if not os.path.exists(p) or sha256(p) != h:
            diffs.append(f"frozen model file {f} is changed or missing")
    for c, h in man["code"].items():
        p = os.path.join(root, c)
        if not os.path.exists(p) or sha256(p) != h:
            diffs.append(f"{c} differs from the frozen one")
    now = lib_versions()
    diffs += [f"{k} {now.get(k)} (frozen with {v})" for k, v in man["libraries"].items() if now.get(k) != v]
    rules = tester_rules()
    diffs += [f"{k} = {rules.get(k)} (frozen {v})" for k, v in man["tester"].items() if rules.get(k) != v]
    if features.extractor_id() != man["extractor"]:
        diffs.append("calibrate.py / features.py differ from the frozen ones (the models would be refused)")
    return diffs


# ---------------------------------------------------------------- plan and labels
def load_plan(path):
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    problems, seen = [], set()
    for line, r in enumerate(rows, 2):
        lack = [c for c in PLAN_COLUMNS if r.get(c) is None]
        if lack:
            problems.append(f"line {line}: no column {', '.join(lack)}")
            continue
        r.update({k: (v or "").strip() for k, v in r.items() if k})
        comp, health, fault = r["component"], r["health"], r["fault"]
        if not r["id"] or r["id"] in seen:
            problems.append(f"line {line}: id {r['id']!r} is empty or used twice")
        seen.add(r["id"])
        if comp not in synth.COMPONENTS:
            problems.append(f"line {line}: component {comp!r} is not one of {', '.join(synth.COMPONENTS)}")
        elif health not in ("good", "faulty", "boundary"):
            problems.append(f"line {line}: health {health!r} is not good / faulty / boundary")
        elif health == "good" and fault:
            problems.append(f"line {line}: a good part has no fault ({fault!r})")
        elif health == "faulty" and fault not in synth.FAULTS[comp]:
            problems.append(f"line {line}: fault {fault!r} is not one of synth's for {comp}: "
                            f"{', '.join(synth.FAULTS[comp])}")
        if r["in_dev"] not in ("yes", "no"):
            problems.append(f"line {line}: in_dev {r['in_dev']!r} is not yes / no")
    if problems:
        raise SystemExit(f"{path}:\n  " + "\n  ".join(problems))
    return rows


def load_labels(folder):
    path = os.path.join(folder, "labels.csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def _append_label(folder, row):
    path = os.path.join(folder, "labels.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, LABEL_COLUMNS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in LABEL_COLUMNS})


def _save(lines, folder, stem):
    os.makedirs(folder, exist_ok=True)
    name, k = f"{stem}.txt", 2
    while os.path.exists(os.path.join(folder, name)):
        name, k = f"{stem}_{k}.txt", k + 1
    with open(os.path.join(folder, name), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return name


def value_text(res):
    """What the owner sees after a capture: where it was measured and the value, no verdict."""
    f, rr, z = res["f_hz"], res["rr"], res["z"]
    kind = "nonlinear (diode/LED/Zener)" if res["nonlinear"] else autorange.describe(z, f, rr)
    return f"{f:.4g} Hz, Rr {rr:g} ohm: |Z| {autorange.fmt_ohm(abs(z))}, {kind}"


# ---------------------------------------------------------------- collect
def collect(plan_rows, measure, folder, zero_path, take=1, ask=input, log=print, today=None):
    """Capture each planned part once (this take). measure() -> dict(lines, f_hz, rr, z, nonlinear)
    for the part plugged in now. Returns how many were saved."""
    today = today or datetime.date.today().isoformat()
    os.makedirs(folder, exist_ok=True)
    zero = reader.zero_cal(reader.load_capture(zero_path))
    if zero[0].ref_counts is None:
        raise SystemExit(f"{zero_path} has no GPIO32 reference reading: take a new zero-cal with case1_frontend_mf")
    zero_name, zero_new = collect_py.zero_copy(zero_path, folder, today)
    have = {(r["part"], r["take"]) for r in load_labels(folder) if r.get("part")}
    saved = 0
    for n, row in enumerate(plan_rows, 1):
        tag = f"[{n}/{len(plan_rows)}] {row['id']}"
        if (row["id"], str(take)) in have:
            log(f"{tag}: take {take} is captured already")
            continue
        if take > 1 and (row["id"], "1") not in have:
            log(f"{tag}: no take 1 yet, and a repeat counts only beside it: capture take 1 first")
            continue
        key = ask(f"{tag}: เสียบ {row['build'] or row['reference']} แล้วกด Enter (s = ข้าม, q = จบ) ").strip().lower()
        if key == "q":
            break
        if key == "s":
            continue
        while True:
            try:
                res = measure()
                log(f"    {value_text(res)}    (plan: {row['reference']})")
            except Exception as e:                       # keep the session going; the part can be redone
                res = None
                log(f"    !! {e}")
            key = None
            while key not in ("", "r", "s"):
                key = ask("    Enter = เก็บ, r = วัดใหม่ (ตัดสินจากค่าที่อ่านได้เท่านั้น: เสียบไม่แน่น / ผิดตัว), "
                          "s = ข้าม ").strip().lower()
            if key == "s" or (key == "" and res is not None):
                break
            if key == "r" and res is not None:
                _save(res["lines"], os.path.join(folder, "discarded"), f"{today}_{row['id']}_take{take}")
        if res is None or key == "s":
            continue
        if zero_new:
            shutil.copy2(zero_path, os.path.join(folder, zero_name))
            _append_label(folder, dict(file=zero_name, drive_hz="1000", firmware=collect_py.FIRMWARE,
                                       frontend="case1", rr_ohm=f"{collect_py.RR_ACTUAL[1000.0]:g}", component="-",
                                       health="zero", notes=f"no DUT; zero-cal copied from {os.path.basename(zero_path)} "
                                       f"by heldout.py (offsets A {zero[0].offset_counts:.1f}, B {zero[1].offset_counts:.1f} "
                                       f"counts; ref {zero[0].ref_counts:.2f})"))
            zero_new = False
        name = _save(res["lines"], folder, f"{today}_{row['id']}" + (f"_take{take}" if take > 1 else ""))
        _append_label(folder, dict(file=name, drive_hz=f"{res['f_hz']:g}", firmware=collect_py.FIRMWARE,
                                   frontend="case1", rr_ohm=f"{res['rr']:g}", zero_cal=zero_name,
                                   component=row["component"], health=row["health"], fault=row["fault"],
                                   reference=row["reference"], notes=f"heldout.py auto; {value_text(res)}",
                                   part=row["id"], take=str(take)))
        saved += 1
    return saved


RR_NAMES = {"220": 220.0, "1k": 1000.0, "10k": 10000.0, "100k": 100000.0}


def confirm_rr(actual, rr_now, ask=input):
    """Where the Rr jumper is, asked once before the first part. Nothing in a capture shows it: the
    reading cancels Rr out (I*Rr/A = V_B/A), so a wrong belief gives values off by the ratio of the
    two and no error (2026-12-10 review: a jumper left elsewhere by collect.py or by hand)."""
    rr_now = autorange.snap_rr(rr_now, actual.values())      # `rr 1k` typed by hand: the 1k position
    while True:
        key = ask(f"สายเลือก Rr อยู่ที่ตัว {rr_now:g} ohm ใช่ไหม? Enter = ใช่ หรือพิมพ์ตำแหน่งที่อยู่จริง "
                  f"({' / '.join(RR_NAMES)}) ").strip().lower()
        if not key:
            return rr_now
        if key in RR_NAMES:
            return actual[RR_NAMES[key]]


def board_measure(port, actual, zero, settings_path=None, rr=None, ask=input):
    """measure() for collect on the board: `auto` from wherever the jumper is (rr, else
    board_settings.json). Every move is recorded there as it happens (autorange.save_rr), so a
    capture that fails after a move can't leave the next part with the old position."""
    settings_path = settings_path or autorange.SETTINGS
    state = {"rr": autorange.snap_rr(float(rr) if rr else autorange.load_rr(settings_path, actual[synth.DEFAULT_RR]),
                                     actual.values())}

    def moved(want):
        state["rr"] = want
        autorange.save_rr(want, settings_path)

    def measure():
        lines, _, _, z, _, f_hz, rr_end, nonlinear = autorange.board_flow(port, state["rr"], actual, zero,
                                                                          ask=ask, moved=moved)
        moved(rr_end)
        return dict(lines=lines, f_hz=f_hz, rr=rr_end, z=z, nonlinear=nonlinear)
    return measure


# ---------------------------------------------------------------- score
def _band_key(band):
    return "none" if band is None else f"{band[0]:g}-{band[1]:g}"


def score_rows(folder, plan_by_id, model_dir):
    """Every capture in folder answered by the tester with the models in model_dir, under each band."""
    old = verify.MODEL_DIR, verify.REVIEW_BAND
    verify.MODEL_DIR = model_dir
    verify._CACHE.clear()
    out = []
    try:
        for r in load_labels(folder):
            if r["health"] == "zero" or not r.get("part"):
                continue
            raw = eval_real.raw_for(r, cycles=None, root=folder)     # the whole burst, as `auto` uses it
            ml = verify.verify(raw)
            res = dict(part=r["part"], take=int(r["take"]), file=r["file"], component=r["component"],
                       health=r["health"], fault=r["fault"], drive_hz=float(r["drive_hz"]),
                       in_dev=plan_by_id.get(r["part"], {}).get("in_dev", "?"), p_faulty=verify.p_faulty(ml),
                       type=ml["type"])
            for band in BANDS:
                verify.REVIEW_BAND = band if band else (2.0, 2.0)     # an empty band
                res[_band_key(band)] = autorange.judge(raw, ml)["verdict"]
            out.append(res)
    finally:
        verify.MODEL_DIR, verify.REVIEW_BAND = old
        verify._CACHE.clear()
    return out


def outcome(res, band=BANDS[0]):
    """right / wrong (a GOOD or FAULTY that is not the label) / REVIEW / OUT_OF_RANGE."""
    got = res[_band_key(band)]
    if got == ("GOOD" if res["health"] == "good" else "FAULTY"):
        return "right"
    return "wrong" if got in ("GOOD", "FAULTY") else got


def mcnemar_exact(b, c):
    """Two-sided exact McNemar p: b parts right only with model A, c right only with model B."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n)


def _ci(k, n):
    lo, hi = eval_real.wilson(k, n)
    return f"{k}/{n} ({100 * lo:.0f}-{100 * hi:.0f} %)" if n else "-"


def _row(name, results, band=BANDS[0]):
    o = [outcome(r, band) for r in results]
    right, wrong = o.count("right"), o.count("wrong")
    return (f"| {name} | {len(o)} | {right} | {wrong} | {o.count('REVIEW')} | {o.count('OUT_OF_RANGE')} | "
            f"{_ci(right, len(o))} | {_ci(right, right + wrong)} |")


def report(results, plan_rows, diffs, manifest, compare=None):
    first = {r["part"]: r for r in sorted(results, key=lambda r: r["take"]) if r["take"] == 1}
    scored = [r for r in first.values() if r["health"] in ("good", "faulty")]
    head = ("| group | n | right | wrong | REVIEW | OUT_OF_RANGE | right / n (95 % CI) | right / decided (95 % CI) |\n"
            "|---|---|---|---|---|---|---|---|")
    out = [f"# Held-out test: report ({datetime.date.today().isoformat()})", "",
           f"Frozen tester: {manifest.get('frozen', '?')}, git {manifest.get('git', {}).get('head', '?')[:10]}"
           + (f" (uncommitted then: {', '.join(manifest['git']['changed'])})" if manifest.get("git", {}).get("changed") else ""),
           "This checkout: " + ("the frozen tester." if not diffs else "**differs from the frozen tester:** "
                                + "; ".join(diffs)), "",
           f"Planned parts {len(plan_rows)}; first takes {len(first)} ({len(scored)} scored, "
           f"{len(first) - len(scored)} boundary); repeats {sum(r['take'] > 1 for r in results)}.", "",
           "## Answers, first take of each part (REVIEW band 0.3-0.7)", "", head, _row("all", scored)]
    for health in ("good", "faulty"):
        out.append(_row(health, [r for r in scored if r["health"] == health]))
    for comp in synth.COMPONENTS:
        part = [r for r in scored if r["component"] == comp]
        if part:
            out.append(_row(comp, part))
    out += ["", "## Confusion by type, first takes", "",
            "| label | n | GOOD | FAULTY | REVIEW | OUT_OF_RANGE | right / n (95 % CI) |", "|---|---|---|---|---|---|---|"]
    groups = [(f"{c} {h}", [r for r in scored if r["component"] == c and r["health"] == h])
              for c in synth.COMPONENTS for h in ("good", "faulty")]
    groups += [(f"all {h}", [r for r in scored if r["health"] == h]) for h in ("good", "faulty")]
    for name, rs in groups:
        if rs:
            got = [r[_band_key(BANDS[0])] for r in rs]
            right = sum(outcome(r) == "right" for r in rs)
            out.append(f"| {name} | {len(rs)} | " + " | ".join(str(got.count(v)) for v in
                       ("GOOD", "FAULTY", "REVIEW", "OUT_OF_RANGE")) + f" | {_ci(right, len(rs))} |")
    good_called = [r for r in scored if r["health"] == "good" and outcome(r) == "right" and r.get("type")]
    if good_called:
        out.append("")
        out.append(f"Detected type on good parts called GOOD: "
                   f"{_ci(sum(r['type'] == r['component'] for r in good_called), len(good_called))}")
    out += ["", "## Strata (docs/LITERATURE.md §8)", "", head,
            _row("value in the development set", [r for r in scored if r["in_dev"] == "yes"]),
            _row("new value", [r for r in scored if r["in_dev"] == "no"]),
            _row("drive 1 kHz", [r for r in scored if r["drive_hz"] >= 999]),
            _row("drive below 1 kHz", [r for r in scored if r["drive_hz"] < 999])]
    out += ["", "## REVIEW band", "", head.replace("| group |", "| band |")]
    out += [_row(_band_key(b) if b else "no band", scored, b) for b in BANDS]
    repeats = [r for r in results if r["take"] > 1 and r["part"] in first]
    if repeats:
        out += ["", "## Repeats (not added to n)", "", "| part | take | answer | first take | same |", "|---|---|---|---|---|"]
        for r in sorted(repeats, key=lambda r: (r["part"], r["take"])):
            a, b = r[_band_key(BANDS[0])], first[r["part"]][_band_key(BANDS[0])]
            out.append(f"| {r['part']} | {r['take']} | {a} | {b} | {'yes' if a == b else 'no'} |")
    boundary = [r for r in first.values() if r["health"] == "boundary"]
    if boundary:
        out += ["", "## Boundary parts (not scored)", "", "| part | component | fault | answer | p_faulty |", "|---|---|---|---|---|"]
        out += [f"| {r['part']} | {r['component']} | {r['fault']} | {r[_band_key(BANDS[0])]} | {r['p_faulty']:.2f} |"
                for r in sorted(boundary, key=lambda r: r["part"])]
    todo = [p["id"] for p in plan_rows if p["id"] not in first]
    if todo:
        out += ["", f"Not captured yet: {', '.join(todo)}"]
    if compare is not None:
        other = {r["part"]: r for r in compare if r["take"] == 1}
        pairs = [(r, other[r["part"]]) for r in scored if r["part"] in other]
        b = sum(outcome(x) == "right" and outcome(y) != "right" for x, y in pairs)
        c = sum(outcome(x) != "right" and outcome(y) == "right" for x, y in pairs)
        out += ["", "## Paired comparison (McNemar, exact)", "",
                f"{len(pairs)} parts: right only with the frozen model {b}, only with the other {c}; "
                f"p = {mcnemar_exact(b, c):.3g}"]
    # one row per capture, so nobody needs eval_real.py on this folder (it scores another way)
    out += ["", "## Every capture", "", "| file | part | take | label | answer | p_faulty | type | drive Hz |",
            "|---|---|---|---|---|---|---|---|"]
    out += [f"| {r['file']} | {r['part']} | {r['take']} | {r['component']} {r['health']}"
            f"{' (' + r['fault'] + ')' if r['fault'] else ''} | {r[_band_key(BANDS[0])]} | {r['p_faulty']:.2f} | "
            f"{r['type']} | {r['drive_hz']:g} |" for r in sorted(results, key=lambda r: (r["part"], r["take"]))]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- CLI
def _plan_or_template(folder):
    path = os.path.join(folder, "plan.csv")
    if not os.path.exists(path):
        raise SystemExit(f"no {path} yet. Write it before measuring, one row per part:\n  "
                         + ",".join(PLAN_COLUMNS) + "\n  C-01,C,faulty,esr,100 nF film (meter 98.7 nF) + 220 ohm 1 %,"
                         "\"C in series with R, on the breadboard\",no,ESR/X_C ~0.15")
    return load_plan(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--folder", default=HELDOUT, help="held-out folder (default hardware/captures/heldout)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze").add_argument("--force", action="store_true", help="freeze again (a new model)")
    sub.add_parser("check")
    sub.add_parser("status")
    c = sub.add_parser("collect")
    c.add_argument("--only", help="comma-separated part ids")
    c.add_argument("--take", type=int, default=1, help="2, 3, ... for a repeat on another day")
    c.add_argument("--port", default="auto")
    c.add_argument("--zero", default=autorange.ZERO, help="zero-cal capture (default tools/zero_capture.txt)")
    c.add_argument("--rr", type=float, help="Rr connected now, ohm (default: asked, from tools/board_settings.json)")
    c.add_argument("--rr-values", default=",".join(f"{v:g}" for v in autorange.DEFAULT_RR_VALUES))
    c.add_argument("--allow-changed", action="store_true", help="collect although the code differs from the freeze")
    s = sub.add_parser("score")
    s.add_argument("--compare", metavar="MODEL_DIR", help="also score with these models, paired (McNemar)")
    args = ap.parse_args(argv)
    model_dir = os.path.join(args.folder, "model")

    if args.cmd == "freeze":
        man = freeze(out=model_dir, force=args.force)
        print(f"frozen in {model_dir}: extractor {man['extractor']}, git {man['git']['head'][:10]}")
        if man["git"]["changed"]:
            print("  uncommitted changes in: " + ", ".join(man["git"]["changed"])
                  + "\n  commit them, freeze again with --force, then tag the commit (git tag model-v1)")
        else:
            print(f"  now tag this commit: git tag model-v1 {man['git']['head'][:10]}")
        return 0
    if not os.path.exists(os.path.join(model_dir, "MANIFEST.json")):
        raise SystemExit(f"not frozen yet: python3 hardware/heldout.py freeze  (folder {args.folder})")
    diffs = check(model_dir)
    if args.cmd == "check":
        print("the frozen tester" if not diffs else "differs from the frozen tester:\n  " + "\n  ".join(diffs))
        return 0 if not diffs else 1
    plan_rows = _plan_or_template(args.folder)
    if args.cmd == "status":
        takes = {}
        for r in load_labels(args.folder):
            if r.get("part"):
                takes.setdefault(r["part"], []).append(r["take"])
        for p in plan_rows:
            print(f"{p['id']:>8s}  {p['component']:3s} {p['health']:8s} {p['fault'] or '-':14s} "
                  f"takes {','.join(takes.get(p['id'], [])) or '-':6s} {p['reference']}")
        print(f"{sum(p['id'] in takes for p in plan_rows)}/{len(plan_rows)} parts captured")
        return 0
    if args.cmd == "collect":
        if diffs and not args.allow_changed:
            raise SystemExit("the code differs from the frozen tester, so these would not be its answers:\n  "
                             + "\n  ".join(diffs) + "\n(--allow-changed to collect anyway)")
        rows = plan_rows
        if args.only:
            want = set(args.only.split(","))
            rows = [p for p in plan_rows if p["id"] in want]
            if not rows:
                raise SystemExit(f"no part {args.only} in plan.csv")
        if not os.path.exists(args.zero):
            raise SystemExit(f"zero-cal file not found: {args.zero}")
        zero = reader.zero_cal(reader.load_capture(args.zero))
        actual = dict(zip(synth.RR_OPTIONS, (float(x) for x in args.rr_values.split(","))))
        import warnings
        warnings.filterwarnings("ignore", category=UserWarning)
        port = autorange.find_port(args.port)
        rr0 = (autorange.snap_rr(args.rr, actual.values()) if args.rr
               else confirm_rr(actual, autorange.load_rr(default=actual[synth.DEFAULT_RR])))
        autorange.save_rr(rr0)
        measure = board_measure(port, actual, zero, rr=rr0)
        n = collect(rows, measure, args.folder, args.zero, take=args.take)
        print(f"\n{n} captured. The answers stay hidden until: python3 hardware/heldout.py score")
        return 0
    plan_by_id = {p["id"]: p for p in plan_rows}
    with open(os.path.join(model_dir, "MANIFEST.json")) as fh:
        manifest = json.load(fh)
    import warnings
    warnings.filterwarnings("ignore", category=UserWarning)
    if diffs:
        print("warning: this checkout differs from the frozen tester (the report says how):\n  "
              + "\n  ".join(diffs) + "\n  to score the frozen tester: git checkout model-v1", file=sys.stderr)
    results = score_rows(args.folder, plan_by_id, model_dir)
    compare = score_rows(args.folder, plan_by_id, args.compare) if args.compare else None
    text = report(results, plan_rows, diffs, manifest, compare)
    with open(os.path.join(args.folder, "report.md"), "w") as fh:
        fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
