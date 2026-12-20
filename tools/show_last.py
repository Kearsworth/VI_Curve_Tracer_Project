"""
show_last.py — the tester's screen for the part just measured (`show` in the board page).

  python3 tools/show_last.py                 # window: tools/last_capture.txt with the Rr it was taken at
  python3 tools/show_last.py --save out.png  # write the screen to a PNG instead
  python3 tools/show_last.py --file F --rr 1022   # any capture

Same steps as autorange.py's answer: reader.parse_capture -> frontend_to_raw (zero-cal from
tools/zero_capture.txt, drift correction, phase alignment) -> verify -> autorange.judge, and the
drawing of hardware/demo_replay.py (V-I signature, raw waveforms, lock-in value, final answer).
Rr: tools/last_capture.json, which the board page writes after every capture and `auto`; else
tools/board_settings.json (warned, since `rr` may have been typed since).
"""
import argparse
import datetime
import json
import os
import pathlib
import sys
import warnings

import numpy as np

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(ROOT / "hardware"))
sys.path.insert(0, str(ROOT / "vi_ml"))
import autorange  # noqa: E402
import calibrate  # noqa: E402
import demo_replay  # noqa: E402
import reader  # noqa: E402
import verify  # noqa: E402

LAST = TOOLS / "last_capture.txt"
META = TOOLS / "last_capture.json"
SETTINGS = TOOLS / "board_settings.json"
ZERO = TOOLS / "zero_capture.txt"


def capture_rr(path, rr_arg):
    """(Rr in ohm, a note or None) for the capture at path."""
    if rr_arg:
        return autorange.snap_rr(rr_arg), None
    if path == LAST and META.exists():
        try:
            m = json.loads(META.read_text())
            if abs(m.get("mtime", 0) - LAST.stat().st_mtime) < 1:
                return float(m["rr"]), None
        except (OSError, ValueError, KeyError):
            pass
    try:
        rr = float(json.loads(SETTINGS.read_text())["rr"])
    except (OSError, ValueError, KeyError):
        rr = 1022.0
    return rr, f"Rr {rr:g} Ω จาก board_settings.json (ไม่มีบันทึก Rr ของ capture นี้: เช็กว่าตรงกับ jumper)"


def analyse(path, rr):
    lines = path.read_text().splitlines()
    cap = reader.parse_capture(lines)
    kw = {}
    if ZERO.exists():
        kw["cal_a"], kw["cal_b"] = reader.zero_cal(reader.load_capture(str(ZERO)))
    raw = reader.frontend_to_raw(cap, Rr=rr, **kw)
    ml = verify.verify(raw)
    ans = autorange.judge(raw, ml)
    f_hz = float(cap.meta.get("drive_freq_hz", 1000.0))
    if ans["range"] == "open":
        value = "— (ไม่มีกระแสที่วัดได้)"
    elif ans["range"] == "nonlinear":
        value = "ไม่เชิงเส้น (ไดโอด/LED/ซีเนอร์)"
    else:
        value = autorange.describe(autorange.lockin_z(raw), f_hz, rr).replace(" ohm", " Ω")
    return raw, ml, ans, value, f_hz


def draw(fig, path, rr, note):
    raw, ml, ans, value, f_hz = analyse(path, rr)
    sig = calibrate.calibrate(raw)
    A = raw["A"]
    fig.clf()
    gs = fig.add_gridspec(2, 2, width_ratios=[1.05, 1], height_ratios=[1, 1.15], wspace=0.22, hspace=0.32)
    ax = fig.add_subplot(gs[:, 0])
    ax.axhline(0, color="#d6d9de", lw=0.8)
    ax.axvline(0, color="#d6d9de", lw=0.8)
    ax.plot(sig[:, 0], sig[:, 1], color="#2A6FCB", lw=2.4)
    ax.set_xlim(-1.15, 1.15)
    ax.set_ylim(-1.15, 1.15)
    ax.set_aspect("equal", "box")
    ax.set_xlabel("V / A  (แรงดันคร่อม DUT)")
    ax.set_ylabel("I · Rr / A  (กระแส)")
    ax.set_title("V-I signature (360 จุดตามเฟสของตัวขับ)", fontsize=13)

    axw = fig.add_subplot(gs[0, 1])
    deg = np.degrees(raw["phase"])
    axw.scatter(deg, raw["v"] / A, s=4, color="#2A6FCB", label="V / A")
    axw.scatter(deg, raw["i"] * rr / A, s=4, color="#E8743B", label="I · Rr / A")
    axw.set_xlim(0, 360)
    axw.set_xticks([0, 90, 180, 270, 360])
    axw.set_ylim(-1.1, 1.1)
    axw.set_xlabel("drive phase (องศา)")
    axw.set_title(f"ข้อมูลจริงจากบอร์ด: {len(deg)} จุด, {f_hz:.4g} Hz, Rr {rr:g} Ω", fontsize=12)
    axw.legend(loc="upper right", fontsize=9, frameon=False, markerscale=3)
    axw.grid(True, color="#eceef1")

    axt = fig.add_subplot(gs[1, 1])
    axt.axis("off")
    when = datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime("%H:%M:%S")
    p_faulty = verify.p_faulty(ml)
    lines = [   # text, size, colour, gap to the next line
        (f"วัดเมื่อ {when}   แอมพลิจูดขับ A = {A:.2f} V", 11, "#5F6B7D", 0.11),
        (f"ค่าที่วัดได้ (lock-in): {value}", 13, "#14213D", 0.11),
        (None if ans["range"] in ("open", "nonlinear") else
         (f"|Z|/Rr = {ans['ratio']:.2f}   (ช่วงที่ตัดสินได้ 0.25–4)", 12, "#14213D", 0.12)),
        (f"โมเดล: {ml['verdict']}  (p_faulty {p_faulty:.2f})"
         + (f", ชนิด {ml['type']}" if ml["verdict"] == "GOOD" else ""), 13, "#14213D", 0.13),
    ]
    y = 0.98
    for item in filter(None, lines):
        text, size, colour, gap = item
        axt.text(0.0, y, text, fontsize=size, color=colour, va="top", transform=axt.transAxes)
        y -= gap
    v = ans["verdict"]
    axt.text(0.0, y - 0.02, "คำตอบของเครื่อง", fontsize=12, color="#5F6B7D", va="top", transform=axt.transAxes)
    axt.text(0.0, y - 0.12, v, fontsize=28, color=demo_replay.COLOURS[v], fontweight="bold", va="top",
             transform=axt.transAxes)
    axt.text(0.0, y - 0.34, f"{demo_replay.VERDICT_TH[v]}: {demo_replay.why(ans)}", fontsize=11,
             color="#3A4657", va="top", transform=axt.transAxes)
    if v != "GOOD":
        what = {"open": "วงจรเปิด", "short": "ช็อต"}.get(ans["range"])
        axt.text(0.0, 0.07, ("ไม่แสดงชนิด: " + (f"เครื่องเห็น{what} " if what else "อุปกรณ์ไม่ได้ตอบ GOOD ")
                             + f"(โมเดลเดาว่า {ml['type']} แต่โมเดลชนิดเรียนจากของดีเท่านั้น อย่าเชื่อ)"),
                 fontsize=9.5, color="#5F6B7D", va="bottom", transform=axt.transAxes)
    if note:
        axt.text(0.0, 0.0, note, fontsize=9, color="#B4441B", va="bottom", transform=axt.transAxes)
    fig.suptitle(f"AI Components Tester — {path.name}", fontsize=11, color="#5F6B7D", x=0.02, ha="left")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", default=str(LAST))
    ap.add_argument("--rr", type=float, help="Rr the capture was taken at, ohm")
    ap.add_argument("--save", metavar="PNG", help="write the screen to this file instead of a window")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    path = pathlib.Path(args.file).resolve()
    if not path.exists():
        sys.exit(f"no capture at {path}: measure something first (Enter or auto)")
    rr, note = capture_rr(path, args.rr)

    import matplotlib
    if args.save:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": demo_replay.pick_font(), "axes.unicode_minus": False,
                         "axes.edgecolor": "#c3c8d0", "xtick.color": "#5F6B7D", "ytick.color": "#5F6B7D"})
    fig = plt.figure(figsize=(13, 7.2), facecolor="#FCFCFA")
    v = draw(fig, path, rr, note)
    print(f"show: {v} (Rr {rr:g} ohm)" + (f"  [{note}]" if note else ""))
    if args.save:
        fig.savefig(args.save, dpi=110, facecolor=fig.get_facecolor())
        print("saved", args.save)
        return 0
    try:
        fig.canvas.manager.set_window_title("AI Components Tester — last measurement")
    except AttributeError:
        pass
    fig.canvas.mpl_connect("key_press_event", lambda e: plt.close(fig) if e.key in ("q", "escape") else None)
    plt.show()
    return 0


if __name__ == "__main__":
    sys.exit(main())
