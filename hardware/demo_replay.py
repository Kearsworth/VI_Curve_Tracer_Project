"""
demo_replay.py — the tester's screen without the board: replay real labelled captures.

  python3 hardware/demo_replay.py              # presentation order (good parts, faults, out of range)
  python3 hardware/demo_replay.py --all        # every labelled capture in hardware/captures/
  python3 hardware/demo_replay.py --auto 6     # slideshow, 6 s per part
  python3 hardware/demo_replay.py --save out/  # write one PNG per part instead of a window

Each capture goes through exactly what the board run does: reader.frontend_to_raw (zero-cal,
drift correction, phase alignment) -> calibrate -> features -> verify -> autorange.judge. The
window shows the V-I signature, the raw waveforms against drive phase, the lock-in value, the
model's verdict and the tester's final answer.
Keys: right / space / n = next, left / p = previous, q = quit.
Needs trained models (python3 vi_ml/train.py) and matplotlib.
"""
import argparse
import os
import sys
import warnings

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "vi_ml"))
import autorange  # noqa: E402
import calibrate  # noqa: E402
import eval_real  # noqa: E402
import verify  # noqa: E402

PLAYLIST = [   # presentation order: good parts, then faults, then parts the board can't judge
    "2026-11-27_mf1k_R1k.txt", "2026-11-27_mf1k_R100k.txt", "2026-11-27_mf1k_C100n_auto.txt",
    "2026-11-27_1k_D1N4148_fwd.txt", "2026-11-27_mf1k_LED_fwd_ref.txt",
    "2026-11-27_1k_open.txt", "2026-11-27_mf1k_short.txt", "2026-11-27_mf1k_LED_rev.txt",
    "2026-11-27_mf1k_C100n_par_4.7k.txt", "2026-11-27_mf1k_C100n_ser_470.txt",
    "2026-11-27_mf1k_D1N4148_ser_680.txt", "2026-11-27_mf1k_R10.txt", "2026-11-27_mf1k_R1M.txt",
]
TH = {"good": "ดี", "faulty": "เสีย", "boundary": "ก้ำกึ่ง (ระหว่างดีกับเสีย)"}
FAULT_TH = {"open": "วงจรเปิด", "short": "ช็อต", "reversed": "กลับขั้ว", "leak": "รั่ว", "esr": "ESR สูง",
            "degraded": "เสื่อม", "": ""}
COLOURS = {"GOOD": "#1D6A43", "FAULTY": "#B4441B", "OUT_OF_RANGE": "#8A5A00", "REVIEW": "#5B3F99"}
VERDICT_TH = {"GOOD": "ดี", "FAULTY": "เสีย", "OUT_OF_RANGE": "นอกช่วงที่ตัดสินได้", "REVIEW": "ไม่แน่ใจ ให้คนตรวจซ้ำ"}


def pick_font():
    from matplotlib import font_manager as fm
    have = {f.name for f in fm.fontManager.ttflist}
    for name in ("Sarabun", "Thonburi", "Tahoma", "Noto Sans Thai", "Leelawadee UI"):
        if name in have:
            return name
    return "DejaVu Sans"


def why(ans):
    """One Thai line for the judge's reason."""
    rng = ans["range"]
    if ans["verdict"] == "REVIEW":
        lo, hi = verify.REVIEW_BAND
        return f"p_faulty {verify.p_faulty(ans['ml']):.2f} อยู่ในช่วง {lo}–{hi} (เอียงไปทาง {ans['ml']['verdict']})"
    if rng == "open":
        return "ไม่มีกระแสที่วัดได้ = วงจรเปิด"
    if rng == "short":
        return f"|Z| {ans['z_ohm']:.1f} Ω ≈ 0 = ช็อต"
    if rng in ("below", "above"):
        side = "ต่ำ" if rng == "below" else "สูง"
        return f"|Z|/Rr = {ans['ratio']:.2f} {side}กว่าช่วงที่โมเดลเคยเห็น (0.25–4)"
    if rng == "nonlinear":
        return "อุปกรณ์ไม่เชิงเส้น ใช้คำตัดสินของโมเดล"
    return "อยู่ในช่วง ใช้คำตัดสินของโมเดล"


def analyse(row):
    raw = eval_real.raw_for(row, 16)
    ml = verify.verify(raw)
    ans = autorange.judge(raw, ml)
    if ans["range"] == "open":
        value = "— (ไม่มีกระแสที่วัดได้)"
    elif ans["range"] == "nonlinear":   # autorange prints no R/C/L value for these either
        value = "ไม่เชิงเส้น (ไดโอด/LED/ซีเนอร์)"
    else:
        value = autorange.describe(autorange.lockin_z(raw), float(row["drive_hz"]), raw["Rr"]).replace(" ohm", " Ω")
    return raw, ml, ans, value


def draw(fig, row, k, n):
    raw, ml, ans, value = analyse(row)
    sig = calibrate.calibrate(raw)
    A, rr = raw["A"], raw["Rr"]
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
    axw.set_title(f"ข้อมูลจริงจากบอร์ด: {len(deg)} จุด, {row['drive_hz']} Hz, Rr {rr:g} Ω", fontsize=12)
    axw.legend(loc="upper right", fontsize=9, frameon=False, markerscale=3)
    axw.grid(True, color="#eceef1")

    axt = fig.add_subplot(gs[1, 1])
    axt.axis("off")
    comp = "" if row["component"] in ("", "-") else row["component"] + "  "
    if row["health"] == "boundary" and ("outside" in row["reference"] or "at_Rr" in row["file"]):
        truth = comp + "ดี แต่อยู่นอกช่วงที่บอร์ดตัดสินได้"
    else:
        truth = comp + TH.get(row["health"], row["health"])
        if row["fault"]:
            truth += f" ({FAULT_TH.get(row['fault'], row['fault'])})"
    ref = row["reference"].replace(" ohm", " Ω")
    if len(ref) > 70:
        ref = ref.split(" (")[0]
    p_faulty = verify.p_faulty(ml)
    lines = [   # text, size, colour, gap to the next line
        (f"ชิ้นที่ {k + 1} / {n}", 11, "#5F6B7D", 0.11),
        (f"ของจริงคือ: {truth}", 13, "#14213D", 0.11 if ref else 0.13),
        (f"รายละเอียด: {ref}", 10, "#5F6B7D", 0.12) if ref else None,
        (f"ค่าที่วัดได้ (lock-in): {value}" + ("" if ans["range"] in ("open", "nonlinear")
                                              else f"    |Z|/Rr {ans['ratio']:.2f}"), 13, "#14213D", 0.13),
        (f"โมเดล: {ml['verdict']}  (p_faulty {p_faulty:.2f})"   # the type only means something for a GOOD part
         + (f", ชนิด {ml['type']}" if ml["verdict"] == "GOOD" else ""), 13, "#14213D", 0.13),
    ]
    y = 0.98
    for text, size, colour, gap in filter(None, lines):
        axt.text(0.0, y, text, fontsize=size, color=colour, va="top", transform=axt.transAxes)
        y -= gap
    v = ans["verdict"]
    axt.text(0.0, y - 0.02, "คำตอบของเครื่อง", fontsize=12, color="#5F6B7D", va="top", transform=axt.transAxes)
    axt.text(0.0, y - 0.12, v, fontsize=24, color=COLOURS[v], fontweight="bold", va="top", transform=axt.transAxes)
    axt.text(0.0, y - 0.29, f"{VERDICT_TH[v]}: {why(ans)}", fontsize=11, color="#3A4657", va="top",
             transform=axt.transAxes)
    fig.suptitle(row["file"], fontsize=11, color="#5F6B7D", x=0.02, ha="left")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--all", action="store_true", help="every labelled capture, not the presentation list")
    ap.add_argument("--auto", type=float, metavar="SECONDS", help="advance by itself every SECONDS")
    ap.add_argument("--save", metavar="DIR", help="write one PNG per part to DIR instead of opening a window")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore")

    rows = {r["file"]: r for r in eval_real.load_labels() if r["health"] != "zero"}
    files = list(rows) if args.all else [f for f in PLAYLIST if f in rows]
    if not files:
        sys.exit("no labelled captures found in hardware/captures/labels.csv")

    import matplotlib
    if args.save:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": pick_font(), "axes.unicode_minus": False,
                         "axes.edgecolor": "#c3c8d0", "xtick.color": "#5F6B7D", "ytick.color": "#5F6B7D"})
    fig = plt.figure(figsize=(13, 7.2), facecolor="#FCFCFA")

    if args.save:
        os.makedirs(args.save, exist_ok=True)
        for k, f in enumerate(files):
            draw(fig, rows[f], k, len(files))
            out = os.path.join(args.save, f"{k + 1:02d}_{f[:-4]}.png")
            fig.savefig(out, dpi=110, facecolor=fig.get_facecolor())
            print("saved", out)
        return

    state = {"k": 0}

    def show():
        draw(fig, rows[files[state["k"]]], state["k"], len(files))
        fig.canvas.draw_idle()

    def on_key(event):
        if event.key in ("right", " ", "n", "down"):
            state["k"] = (state["k"] + 1) % len(files)
        elif event.key in ("left", "p", "up"):
            state["k"] = (state["k"] - 1) % len(files)
        elif event.key == "q":
            plt.close(fig)
            return
        else:
            return
        show()

    fig.canvas.mpl_connect("key_press_event", on_key)
    try:
        fig.canvas.manager.set_window_title("AI Components Tester — replay of real captures")
    except AttributeError:
        pass
    show()
    if args.auto:
        timer = fig.canvas.new_timer(interval=int(args.auto * 1000))
        timer.add_callback(lambda: on_key(type("E", (), {"key": "right"})()))
        timer.start()
    plt.show()


if __name__ == "__main__":
    main()
