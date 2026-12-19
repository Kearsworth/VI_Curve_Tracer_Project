"""Figures for the technical guide. Run from anywhere: python3 make_figures.py

Uses the repo's own code (synth, calibrate, features, train, reader, eval_real) so every figure
shows what the code really does. Palette: the dataviz reference instance, light mode
(slots 1-4 validated; text in ink colours, recessive grid).
"""
import collections
import os
import re
import sys
import warnings

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "../.."))
IMG = os.path.join(HERE, "img")
sys.path.insert(0, os.path.join(REPO, "vi_ml"))
sys.path.insert(0, os.path.join(REPO, "hardware"))
warnings.filterwarnings("ignore")

import synth, calibrate, features  # noqa: E402,E401

for f in ("Sarabun-Regular.ttf", "Sarabun-Bold.ttf"):
    fm.fontManager.addfont(os.path.join(HERE, "fonts", f))

INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
S1, S2, S3, S4 = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
# status colours of the whole book (STYLE.md §6); always shown with their word
GOOD_C, BAD_C, OOR_C, REV_C = "#1baf7a", "#c62f3b", "#eda100", "#7a5fc0"
STATUS_C = {"GOOD": GOOD_C, "FAULTY": BAD_C, "OUT_OF_RANGE": OOR_C, "REVIEW": REV_C}
MONO = "DejaVu Sans Mono"                     # ships with matplotlib; ASCII only (no Thai glyphs)
plt.rcParams.update({
    "font.family": "Sarabun", "font.size": 9, "axes.unicode_minus": False,
    "svg.fonttype": "path", "savefig.bbox": "tight", "savefig.pad_inches": 0.03,
    "axes.edgecolor": BASE, "axes.linewidth": 0.6, "axes.labelcolor": INK2,
    "axes.titlesize": 9.5, "axes.titlecolor": INK, "text.color": INK,
    "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "xtick.major.width": 0.5, "ytick.major.width": 0.5, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
    "grid.color": GRID, "grid.linewidth": 0.5, "legend.frameon": False, "legend.fontsize": 8,
    "figure.facecolor": "white", "axes.facecolor": "white",
})


def save(fig, name):
    fig.savefig(os.path.join(IMG, name))
    plt.close(fig)
    print("saved", name)


def sample(comp, fault, seed):
    """One synth sample with the wanted fault (None = good), calibrated to 360 points."""
    rng = np.random.default_rng(seed)
    for _ in range(500):
        raw = synth.generate_sample(comp, "good" if fault is None else "faulty", rng)
        if raw["fault"] == fault:
            return calibrate.calibrate(raw), raw
    raise RuntimeError(comp, fault)


def loop_axes(ax, lim=1.15):
    ax.axhline(0, color=GRID, lw=0.6, zorder=0)
    ax.axvline(0, color=GRID, lw=0.6, zorder=0)
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_aspect("equal", "box")
    ax.set_xticks([-1, 0, 1])
    ax.set_yticks([-1, 0, 1])


# ================================================================== chapter 1: overview
EXAMPLES = (   # the book's running example (STYLE.md §4) and one real fault of each, all real captures
    ("R 1 kΩ", "2026-11-27_mf1k_R1k.txt", "ขาด (ไม่มีชิ้นส่วน)", "2026-11-27_1k_open.txt"),
    ("C 100 nF", "2026-11-27_mf1k_C100n_auto.txt", "รั่ว: ต่อ 4.7 kΩ ขนาน", "2026-11-27_mf1k_C100n_par_4.7k.txt"),
    ("ไดโอด 1N4148", "2026-11-27_1k_D1N4148_fwd.txt", "เสื่อม: ต่อ 470 Ω อนุกรม",
     "2026-11-27_mf1k_D1N4148_ser_470.txt"),
)
REF_LINE = dict(color=MUTED, lw=1.0, ls=(0, (3, 2)))   # "the good part, for comparison" in every figure


def real_raw(fname, cycles=16):
    import eval_real
    row = next(r for r in eval_real.load_labels() if r["file"] == fname)
    return eval_real.raw_for(row, cycles), row


def answer_of(fname, cycles=16):
    """(raw, signature, verify result, judge result) of one labelled real capture: the board's own path."""
    import verify
    import autorange
    raw, _ = real_raw(fname, cycles)
    ml = verify.verify(raw)
    return raw, calibrate.calibrate(raw), ml, autorange.judge(raw, ml)


def status_tag(ax, x, y, verdict, transform=None, size=7.6, ha="left"):
    """The verdict word on its status colour (STYLE.md §6: never the colour alone)."""
    ax.text(x, y, f" {verdict} ", transform=transform or ax.transAxes, ha=ha, va="center", fontsize=size,
            color="white", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.25", fc=STATUS_C[verdict], ec="none"))


def fig_examples():
    import verify
    fig, axs = plt.subplots(2, 3, figsize=(6.6, 5.05))
    for c, (name, good_f, fault_name, bad_f) in enumerate(EXAMPLES):
        _, g, gml, gfin = answer_of(good_f)
        _, b, bml, bfin = answer_of(bad_f)
        for r, (sig, fin, ml, label) in enumerate(((g, gfin, gml, "ของดี"), (b, bfin, bml, fault_name))):
            ax = axs[r, c]
            loop_axes(ax, 1.15)
            if r == 1:
                ax.plot(g[:, 0], g[:, 1], zorder=1, **REF_LINE)
            ax.plot(sig[:, 0], sig[:, 1], color=GOOD_C if fin["verdict"] == "GOOD" else BAD_C, lw=1.5, zorder=2)
            if r == 0 and fin["ml"]["type"] == "C":           # the direction the points travel (section 2.4)
                kk = 40
                ax.annotate("", xy=(sig[kk + 12, 0], sig[kk + 12, 1]), xytext=(sig[kk, 0], sig[kk, 1]),
                            arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.0), zorder=3)
            ax.set_title(f"{name}: {label}" if r == 0 else label, fontsize=8.6)
            status_tag(ax, 0.04, 0.9, fin["verdict"])
            note = ("ตอบจากการวัด: ไม่มีกระแส" if fin["range"] == "open" else
                    "ตอบจากการวัด: ช็อต" if fin["range"] == "short" else f"p_faulty {verify.p_faulty(ml):.2f}")
            ax.text(0.96, 0.08, note, transform=ax.transAxes, ha="right", fontsize=7.2, color=INK2)
            if c == 0:
                ax.set_ylabel("I·Rr / A")
            if r == 1:
                ax.set_xlabel("V / A")
    fig.legend([plt.Line2D([], [], **REF_LINE)], ["ของดีในคอลัมน์เดียวกัน (ไว้เทียบ)"], loc="upper center",
               bbox_to_anchor=(0.5, 1.0), fontsize=7.6, handlelength=2.6, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.945), h_pad=2.2, w_pad=0.6)
    save(fig, "examples.svg")


def _dac_lut():
    """sineLUT exactly as case1_frontend_mf's setup() fills it; the constants are read from the sketch."""
    ino = open(os.path.join(REPO, "firmware/esp32/case1/case1_frontend_mf/case1_frontend_mf.ino"),
               encoding="utf-8").read()
    k = {n: int(re.search(rf"\b{n}\s*=\s*(\d+)", ino).group(1))
         for n in ("LUT_SIZE", "DAC_CENTER", "DAC_AMPLITUDE_COUNTS")}
    i = np.arange(k["LUT_SIZE"])
    angle = 2 * np.pi * (i + 0.5) / k["LUT_SIZE"]                       # value at the step's middle
    lut = np.clip(k["DAC_CENTER"] - np.round(k["DAC_AMPLITUDE_COUNTS"] * np.sin(angle)), 0, 255)
    return lut.astype(int), k


def dataflow_steps(fname="2026-11-27_mf1k_C100n_auto.txt", cycles=16):
    """Every intermediate of one real capture on its way through reader.frontend_to_raw, recomputed
    step by step (the function returns only the end) and checked against the function itself."""
    import eval_real
    import reader
    row = next(r for r in eval_real.load_labels() if r["file"] == fname)
    fe = reader.FrontEnd.case1()
    cap = reader.load_capture(os.path.join(eval_real.CAPTURES, fname), max_cycles=cycles)
    zcap = reader.load_capture(os.path.join(eval_real.CAPTURES, row["zero_cal"]))
    cal_a, cal_b, _ = reader.ref_corrected(cap, *reader.zero_cal(zcap, fe=fe))
    sl = reader._whole_cycle_slice(cap.phase)
    counts_a, counts_b = cap.adc_v[sl], cap.adc_i[sl]
    pin_a, pin_b = cal_a.to_volts(counts_a), cal_b.to_volts(counts_b)
    c = reader.trapezoid_gain(cap.meta)
    if c != 1.0:
        basis = np.c_[np.sin(cap.phase[sl]), np.cos(cap.phase[sl])]
        coef = np.linalg.lstsq(basis, pin_a - pin_a.mean(), rcond=None)[0]
        pin_a = pin_a + (1.0 / c - 1.0) * (basis @ coef)
    node_a, node_b = fe.node_from_pin(pin_a, "a"), fe.node_from_pin(pin_b, "b")
    phase = np.mod(cap.phase[sl] + reader.drive_phase_shift(node_a, cap.phase[sl]), 2 * np.pi)
    raw = eval_real.raw_for(row, cycles)
    v, i = fe.dut(pin_a, pin_b, float(row["rr_ohm"]))
    assert np.allclose(v, raw["v"]) and np.allclose(i, raw["i"]) and np.allclose(phase, raw["phase"])
    with open(os.path.join(eval_real.CAPTURES, fname), encoding="utf-8") as fh:
        text = [ln for ln in fh.read().splitlines() if ln and (ln[0].isdigit() or ln.startswith("index"))]
    return dict(row=row, cap=cap, counts_a=counts_a, counts_b=counts_b, pin_a=pin_a, pin_b=pin_b,
                node_a=node_a, node_b=node_b, phase=phase, raw=raw, text=text[:4], fe=fe)


def _step_title(ax, title, sub):
    ax.set_title(title, fontsize=8.8, loc="left", pad=13)
    ax.text(0, 1.035, sub, transform=ax.transAxes, fontsize=6.9, color=INK2, va="bottom")


def fig_dataflow():
    import verify
    import autorange
    d = dataflow_steps()
    raw = d["raw"]
    sig = calibrate.calibrate(raw)
    f = features.extract(sig)
    ml = verify.verify(raw)
    fin = autorange.judge(raw, ml)
    lut, k = _dac_lut()
    deg = np.degrees(d["phase"])
    fig, axs = plt.subplots(2, 4, figsize=(6.9, 4.6), gridspec_kw={"hspace": 0.78, "wspace": 0.62})
    (a1, a2, a3, a4), (b1, b2, b3, b4) = axs

    st = np.arange(len(lut) + 1) * 360 / len(lut)
    a1.step(st, np.r_[lut, lut[-1]], where="post", color=INK2, lw=1.0)
    a1.set_yticks([lut.min(), k["DAC_CENTER"], lut.max()])
    a1.set_ylim(0, 255)
    _step_title(a1, "(ก) รหัส DAC", f"firmware: {len(lut)} ขั้นต่อรอบ")
    a1.set_ylabel("รหัส (0–255)")

    a2.scatter(deg, d["node_a"], s=0.6, color=S1, lw=0, label="node A")
    a2.scatter(deg, d["node_b"], s=0.6, color=S2, lw=0, label="node B")
    a2.set_ylim(-6, 6)
    a2.set_yticks([-5, 0, 5])
    a2.set_ylabel("โวลต์")
    _step_title(a2, "(ข) node A, node B", "วงจร ch A → DUT → Rr")
    a2.legend(loc="lower left", fontsize=6.6, markerscale=6, handletextpad=0.1, borderaxespad=0.1,
              labelspacing=0.2)

    a3.scatter(deg, d["pin_a"], s=0.6, color=S1, lw=0, label="ขา A")
    a3.scatter(deg, d["pin_b"], s=0.6, color=S2, lw=0, label="ขา B")
    a3.legend(loc="lower left", fontsize=6.6, markerscale=6, handletextpad=0.1, borderaxespad=0.1,
              labelspacing=0.2)
    a3.set_ylim(0, 3.3)
    a3.set_yticks([0, 1.5, 3.3])
    a3.set_ylabel("โวลต์")
    _step_title(a3, "(ค) แรงดันที่ขา ADC", "follower + divider")
    for a in (a1, a2, a3):
        a.set_xlim(0, 360)
        a.set_xticks([0, 180, 360])
        a.set_xlabel("drive phase (องศา)")
        a.grid(True, axis="y")
        a.set_axisbelow(True)

    a4.axis("off")
    _step_title(a4, "(ง) count ทาง USB", "ADC 12 บิต → ข้อความ")
    lines = d["text"]
    a4.text(0.0, 0.93, "\n".join(lines), transform=a4.transAxes, va="top", fontsize=5.9, family=MONO,
            linespacing=1.7, color=INK)
    a4.text(0.0, 0.30, "index, เวลา (µs), phase (rad),\ncount ขา A, count ขา B\n(count 0–4095)", transform=a4.transAxes,
            va="top", fontsize=6.6, color=INK2, linespacing=1.35)

    b1.scatter(raw["v"], raw["i"] * 1e3, s=0.6, color=INK2, lw=0)
    b1.set_xlabel("V (โวลต์)")
    b1.set_ylabel("I (mA)")
    b1.axhline(0, color=GRID, lw=0.6, zorder=0)
    b1.axvline(0, color=GRID, lw=0.6, zorder=0)
    _step_title(b1, "(จ) raw: V กับ I", f"reader.py: {len(raw['v'])} จุด")

    loop_axes(b2, 1.15)
    b2.set_anchor("N")                                  # top-aligned with its row
    b2.plot(sig[:, 0], sig[:, 1], color=INK, lw=1.2)
    kk = 40
    b2.annotate("", xy=(sig[kk + 12, 0], sig[kk + 12, 1]), xytext=(sig[kk, 0], sig[kk, 1]),
                arrowprops=dict(arrowstyle="-|>", color=INK2, lw=0.9))
    b2.set_xlabel("V / A")
    b2.set_ylabel("I · Rr / A")
    _step_title(b2, "(ฉ) signature", f"calibrate.py: {len(sig)} จุด")

    b3.axis("off")
    _step_title(b3, "(ช) 14 feature", "features.py")
    txt = "\n".join(f"{n:<12s}{x:>7.2f}" for n, x in zip(features.FEATURE_NAMES, f))
    b3.text(0.0, 0.98, txt, transform=b3.transAxes, va="top", fontsize=5.9, family=MONO, linespacing=1.32)

    b4.axis("off")
    _step_title(b4, "(ซ) คำตอบ", "verify.py + judge")
    import verify as _v
    b4.text(0.0, 0.94, f"โมเดล: ชนิด {ml['type']}\np_faulty {_v.p_faulty(ml):.2f}", transform=b4.transAxes,
            va="top", fontsize=7.4, color=INK, linespacing=1.4)
    status_tag(b4, 0.0, 0.52, fin["verdict"], size=8.4)
    z = autorange.lockin_z(raw)
    w = 2 * np.pi * float(d["row"]["drive_hz"])
    b4.text(0.0, 0.36, f"C {-1 / (w * z.imag) * 1e9:.1f} nF\n+ R อนุกรม {z.real:.0f} Ω\n|Z|/Rr {fin['ratio']:.2f}",
            transform=b4.transAxes, va="top", fontsize=7.4, color=INK, linespacing=1.4)
    save(fig, "dataflow.svg")
    return d, f, ml, fin


# ================================================================== chapter 2: physics
PART_RAMP = ["#24344d", "#5b7398", "#a3b4cc"]      # parts that are neither V nor I: one hue, dark -> light


def _nodes(sig, A):
    """node A and node B (volts) on the 360-point drive-phase grid of a calibrated signature:
    v_n·A = V_DUT and i_n·A = I·Rr = node B, so node A = V_DUT + node B."""
    vb = sig[:, 1] * A
    return sig[:, 0] * A + vb, vb


def _wire(ax, xs, ys, **kw):
    ax.plot(xs, ys, color=kw.pop("color", INK2), lw=kw.pop("lw", 1.1), solid_capstyle="round", **kw)


def fig_divider():
    """The measuring circuit and the real node A / node B of R 1 kΩ and C 100 nF."""
    fig = plt.figure(figsize=(6.9, 2.5))
    gs = fig.add_gridspec(1, 3, width_ratios=[0.78, 1, 1], wspace=0.42)
    ax = fig.add_subplot(gs[0])
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.6, 10.4)
    ax.axis("off")
    ax.set_title("(ก) วงจรวัด", fontsize=8.8, loc="left")
    xs, xc = 1.6, 5.0                                       # source column, DUT/Rr column
    _wire(ax, [xs, xs, xc, xc], [5.9, 9.4, 9.4, 8.6])       # source + -> node A -> DUT top
    _wire(ax, [xc, xc], [6.2, 4.2])                         # DUT bottom -> node B -> Rr top
    _wire(ax, [xc, xc], [1.8, 0.9])
    _wire(ax, [xs, xs, xc], [4.1, 0.9, 0.9])
    ax.add_patch(plt.Circle((xs, 5.0), 0.9, fill=False, ec=INK2, lw=1.1))
    ax.text(xs, 5.0, "~", ha="center", va="center", fontsize=13, color=INK2)
    ax.text(xs - 1.15, 5.0, "วงจรขับ\nA sin($\\omega$t)", ha="right", va="center", fontsize=7.2, color=INK2)
    for (y0, y1, label) in ((6.2, 8.6, "DUT"), (1.8, 4.2, "Rr")):
        ax.add_patch(plt.Rectangle((xc - 0.55, y0), 1.1, y1 - y0, fc="white", ec=INK, lw=1.1, zorder=3))
        ax.text(xc, (y0 + y1) / 2, label, ha="center", va="center", fontsize=7.6, rotation=90, zorder=4)
    for y, col, name, dy, va in ((9.4, S1, "node A", 0.35, "bottom"), (5.2, S2, "node B", -0.25, "top")):
        ax.plot([xc], [y], "o", ms=5.5, color=col, zorder=5)
        ax.text(xc + (0.0 if va == "bottom" else 0.45), y + dy, name, color=col, fontsize=7.6, va=va,
                ha="center" if va == "bottom" else "left", fontweight="bold")
    ax.plot([xc - 0.7, xc + 0.7], [0.9, 0.9], color=INK2, lw=1.1)
    ax.plot([xc - 0.45, xc + 0.45], [0.55, 0.55], color=INK2, lw=1.1)
    ax.plot([xc - 0.2, xc + 0.2], [0.2, 0.2], color=INK2, lw=1.1)
    ax.text(xc + 0.95, 0.55, "GND", fontsize=7.0, color=INK2, va="center")
    ax.annotate("", (xc + 1.75, 9.3), (xc + 1.75, 5.7), arrowprops=dict(arrowstyle="<->", color=INK, lw=0.8))
    ax.text(xc + 2.0, 7.3, "V =\nV$_A$ − V$_B$", fontsize=7.2, va="center", color=INK, linespacing=1.2)
    ax.text(xc + 0.95, 3.0, "I = V$_B$ / Rr", fontsize=7.2, va="center", color=INK)
    out = {}
    for k, (title, f) in enumerate((("(ข) R 1 kΩ: B ขึ้นลงพร้อม A", "2026-11-27_mf1k_R1k.txt"),
                                    ("(ค) C 100 nF: B ถึงยอดก่อน A", "2026-11-27_mf1k_C100n_auto.txt"))):
        raw, _ = real_raw(f)
        sig = calibrate.calibrate(raw)
        na, nb = _nodes(sig, raw["A"])
        deg = np.arange(360)
        a = fig.add_subplot(gs[k + 1])
        a.axhline(0, color=GRID, lw=0.6, zorder=0)
        a.plot(deg, na, color=S1, lw=1.5, label="node A")
        a.plot(deg, nb, color=S2, lw=1.5, label="node B (= I·Rr)")
        a.plot(deg, na - nb, color=INK2, lw=1.0, ls=(0, (3, 2)), label="V คร่อม DUT = A − B")
        a.set_xlim(0, 360)
        a.set_xticks([0, 90, 180, 270, 360])
        a.set_ylim(-5.4, 5.4)
        a.set_title(title, fontsize=8.6, loc="left")
        a.set_xlabel("drive phase (องศา)")
        if k == 0:
            a.set_ylabel("แรงดัน (V)")
        out[f] = (float(np.max(na)), float(np.max(nb)), int(np.argmax(na)), int(np.argmax(nb)))
    h, lab = a.get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=3, bbox_to_anchor=(0.64, 1.1), fontsize=7.4, handlelength=2.2)
    save(fig, "divider.svg")
    return out


RATIO_CASES = (("R 10 Ω (จำลอง)", 10.0),            # the order's cases: one Rr position (1k), three |Z|
               ("R 1 kΩ (วัดจริง)", "2026-11-27_mf1k_R1k.txt"),
               ("R 100 kΩ (จำลอง)", 1e5))
RATIO_REAL = (("R 1 kΩ ที่ตำแหน่ง 10k", "2026-11-27_mf1k_R1k_at_Rr10k.txt"),   # the real captures behind the table
              ("R 1 kΩ ที่ตำแหน่ง 1k", "2026-11-27_mf1k_R1k.txt"),
              ("R 1 MΩ ที่ตำแหน่ง 100k", "2026-11-27_mf1k_R1M.txt"))
RATIO_SEED = 10     # a board draw whose noise per point (13 / 10 counts) is close to the real R 1 kΩ capture's (12 / 10)


def sim_resistor(value, seed=RATIO_SEED, F=1000.0, A=4.66):
    """One simulated capture of a good resistor at Rr position 1k through synth's board model
    (16 cycles x 50 points, like the real captures the book reads)."""
    import autorange
    rr = autorange.DEFAULT_RR_VALUES[1]
    g = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
    v, i = synth._linear_at("R", {"R": value}, F, rr, A, g)
    return synth.board_capture(v, i, rr, F, A, np.random.default_rng(seed), n_raw=16 * 50, n_cycles=16)


def ratio_case(src):
    """(raw, signature, verify result, judge result) of a real capture (file name) or a simulated resistor (ohms)."""
    import verify
    import autorange
    if isinstance(src, str):
        return answer_of(src)
    raw = sim_resistor(src)
    ml = verify.verify(raw)
    return raw, calibrate.calibrate(raw), ml, autorange.judge(raw, ml)


def ratio_spread(n=40):
    """The same two simulated resistors over n board draws: the |Z| read and the answers given."""
    import verify
    import autorange
    out = {}
    for name, value in (RATIO_CASES[0], RATIO_CASES[2]):
        zs, answers = [], {}
        for seed in range(n):
            raw = sim_resistor(value, seed)
            fin = autorange.judge(raw, verify.verify(raw))
            zs.append(fin["z_ohm"])
            key = f"{fin['verdict']} ({fin['range']})"
            answers[key] = answers.get(key, 0) + 1
        out[name] = dict(z_min=float(min(zs)), z_max=float(max(zs)), answers=answers)
    return out


def amp_noise(phase, y, kmax=5):
    """(amplitude of the fundamental, per-point noise): least squares on harmonics 0..kmax against the drive
    phase; the noise is the std of what those harmonics don't explain."""
    X = np.column_stack([np.ones_like(phase)] +
                        [f(k * phase) for k in range(1, kmax + 1) for f in (np.cos, np.sin)])
    c = np.linalg.lstsq(X, y, rcond=None)[0]
    return float(np.hypot(c[1], c[2])), float(np.std(y - X @ c))


def fig_ratio():
    """Signal against noise in ADC counts, and the signature, for |Z| = 10 ohm, 1 kohm and 100 kohm at Rr position 1k."""
    lsb = synth.HW["node_lsb_v"]                    # volts at the node per ADC count
    fig, axs = plt.subplots(2, 3, figsize=(6.9, 4.75), gridspec_kw=dict(height_ratios=[0.78, 1]))
    out = []
    for c, (name, src) in enumerate(RATIO_CASES):
        raw, sig, ml, fin = ratio_case(src)
        va, vn = amp_noise(raw["phase"], raw["v"])
        ia, inn = amp_noise(raw["phase"], raw["i"] * raw["Rr"])
        vals = np.array([va, vn, ia, inn]) / lsb
        ax = axs[0, c]
        xs = [0.0, 0.75, 2.05, 2.8]
        ax.bar(xs, vals, width=0.68, color=[S1, BASE, S2, BASE])
        for x, val in zip(xs, vals):
            ax.text(x, val + 10, f"{val:.0f}", ha="center", va="bottom", fontsize=7.4, color=INK)
        ax.set_xticks([0.375, 2.425])
        ax.set_xticklabels(["V คร่อม DUT", "I·Rr (node B)"], fontsize=7.4)
        ax.set_ylim(0, 560)
        ax.set_yticks([0, 250, 500])
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_title(name, fontsize=8.8)
        if c == 0:
            ax.set_ylabel("count ของ ADC")
        b = axs[1, c]
        loop_axes(b, 1.1)
        b.plot(sig[:, 0], sig[:, 1], color=INK, lw=1.3)
        status_tag(b, 0.04, 0.91, fin["verdict"])
        if fin["range"] in ("open", "short"):
            b.text(0.04, 0.78, "ช็อต" if fin["range"] == "short" else "ขาด", transform=b.transAxes, fontsize=7.4,
                   color=INK2)
        b.text(0.96, 0.07, f"|Z|/Rr = {fin['ratio']:.2g}", transform=b.transAxes, ha="right", fontsize=7.6)
        b.set_xlabel("V / A")
        if c == 0:
            b.set_ylabel("I·Rr / A")
        out.append(dict(name=name, counts=vals.round(1).tolist(), z=fin["z_ohm"], ratio=fin["ratio"],
                        verdict=fin["verdict"], range=fin["range"], type=ml["type"]))
    handles = [plt.Rectangle((0, 0), 1, 1, color=S1), plt.Rectangle((0, 0), 1, 1, color=S2),
               plt.Rectangle((0, 0), 1, 1, color=BASE)]
    fig.legend(handles, ["ยอดคลื่น V", "ยอดคลื่น I·Rr", "noise ต่อจุด (ส่วนเบี่ยงเบนมาตรฐาน)"],
               loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.035), fontsize=7.6)
    fig.tight_layout(h_pad=1.2, w_pad=0.8)
    save(fig, "ratio.svg")
    real = []
    for name, f in RATIO_REAL:                       # the table's numbers: the same measure on real captures
        raw, _, ml, fin = answer_of(f)
        va, vn = amp_noise(raw["phase"], raw["v"])
        ia, inn = amp_noise(raw["phase"], raw["i"] * raw["Rr"])
        real.append(dict(name=name, counts=(np.array([va, vn, ia, inn]) / lsb).round(1).tolist(),
                         ratio=fin["ratio"], verdict=fin["verdict"], type=ml["type"]))
    return dict(figure=out, real=real, spread=ratio_spread())


MINMAX = (("R 1 kΩ ตำแหน่ง 1k", "2026-11-27_mf1k_R1k.txt", PART_RAMP[2], "-", 3.8),
          ("R 100 kΩ ตำแหน่ง 100k", "2026-11-27_mf1k_R100k.txt", PART_RAMP[0], (0, (2.5, 1.6)), 1.3),
          ("R 2 kΩ ตำแหน่ง 1k", "2026-11-27_mf1k_R2k.txt", PART_RAMP[1], "-", 1.4))


def fig_minmax():
    """Real R 1k, R 100k and R 2k (top) and an empty socket (bottom): physical units, divided by the common
    factors (calibrate.calibrate), and stretched per axis (what the project does NOT do)."""
    fig, axs = plt.subplots(2, 3, figsize=(6.9, 4.85))
    titles = (("(ก) ก่อนหาร: โวลต์กับมิลลิแอมป์", "(ข) V/A และ I·Rr/A (ที่ใช้จริง)", "(ค) ยืดแต่ละแกนให้เต็ม −1…1"),
              ("(ง) ไม่มีชิ้นส่วน: ก่อนหาร", "(จ) V/A และ I·Rr/A", "(ฉ) ยืดแต่ละแกน"))
    rows = (MINMAX, (("ไม่มีชิ้นส่วน (เหมือนชิ้นที่ขาด)", "2026-11-27_1k_open.txt", INK, "-", 1.3),))
    out = {}
    for r, parts in enumerate(rows):
        for name, f, col, ls, lw in parts:
            raw, _ = real_raw(f)
            sig = calibrate.calibrate(raw)
            A, rr = raw["A"], raw["Rr"]
            v, i_ma = sig[:, 0] * A, sig[:, 1] * A / rr * 1e3
            mm = [2 * (x - x.min()) / (x.max() - x.min()) - 1 for x in (sig[:, 0], sig[:, 1])]
            for ax, (x, y) in zip(axs[r], ((v, i_ma), (sig[:, 0], sig[:, 1]), mm)):
                ax.plot(x, y, color=col, ls=ls, lw=lw, label=name)
            out[name] = dict(i_peak_ma=float(np.max(np.abs(i_ma))),
                             slope=float(np.polyfit(sig[:, 0], sig[:, 1], 1)[0]))
        for c, ax in enumerate(axs[r]):
            ax.axhline(0, color=GRID, lw=0.6, zorder=0)
            ax.axvline(0, color=GRID, lw=0.6, zorder=0)
            ax.set_title(titles[r][c], fontsize=8.3, loc="left")
            if c == 0:
                ax.set_xlim(-5, 5)
                ax.set_ylim(-5, 5)
                ax.set_aspect("equal", "box")
                ax.set_xlabel("V (โวลต์)")
                ax.set_ylabel("I (mA)")
            else:
                loop_axes(ax, 1.1)
                ax.set_xlabel("V / A" if c == 1 else "V ที่ยืดแล้ว")
                ax.set_ylabel("I·Rr / A" if c == 1 else "I ที่ยืดแล้ว")
    h, lab = axs[0, 0].get_legend_handles_labels()
    h2, lab2 = axs[1, 0].get_legend_handles_labels()
    fig.legend(h + h2, lab + lab2, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.075), fontsize=7.9,
               handlelength=2.2, columnspacing=1.2)
    fig.tight_layout(w_pad=1.0, h_pad=1.4)
    save(fig, "minmax.svg")
    return out


def v_zero_up(sig):
    """Drive-phase index where V crosses zero going up, from the fundamental of V (FFT bin 1):
    v ≈ a·sin(φ + ψ) gives bin 1 an angle of ψ − 90°, so the crossing is at φ = −ψ."""
    psi = np.degrees(np.angle(np.fft.rfft(sig[:, 0] - sig[:, 0].mean())[1])) + 90.0
    return int(round(-psi)) % len(sig)


def _good_l(seed=2, L=0.25, Q=30.0, A=4.66):
    """A good inductor through synth's board model at the (F, Rr) the tester's ranging picks. 250 mH reads
    |X|/Rr 1.57 at 1 kHz with Rr 1k, the same as the real C 100 nF (1/(2π·1 kHz·99.2 nF) / 1022 Ω), so the
    two ellipses are the same set of points and only the direction differs."""
    p = {"L": L}
    p["rs"] = 2 * np.pi * 1000.0 * L / Q
    F, Rr = synth.tester_range(lambda f, rr: synth._z_linear("L", p, f))
    g = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
    v, i = synth._linear_at("L", p, F, Rr, A, g)
    raw = synth.board_capture(v, i, Rr, F, A, np.random.default_rng(seed), n_cycles=16)
    return calibrate.calibrate(raw), F, Rr


def _frame_no(ax, x, y, k, transform=None):
    ax.text(x, y, str(k), transform=transform or ax.transAxes, ha="center", va="center", fontsize=7.4,
            color="white", fontweight="bold", bbox=dict(boxstyle="circle,pad=0.18", fc=INK, ec="none"))


def fig_rotation():
    """Four moments of a swing, of the real C 100 nF and of a simulated L 100 mH: why C turns clockwise."""
    c_raw, _ = real_raw("2026-11-27_mf1k_C100n_auto.txt")
    c_sig = calibrate.calibrate(c_raw)
    l_sig, lf, lrr = _good_l()
    p0 = {"C": v_zero_up(c_sig), "L": v_zero_up(l_sig)}
    c_sig, l_sig = np.roll(c_sig, -p0["C"], axis=0), np.roll(l_sig, -p0["L"], axis=0)   # index 0: V = 0 rising
    fig, axs = plt.subplots(3, 5, figsize=(6.9, 5.0), gridspec_kw=dict(width_ratios=[1.55, 1, 1, 1, 1]))
    theta = np.arange(360)
    # --- row 0: the swing. position <-> V (blue), speed <-> I (orange)
    a = axs[0, 0]
    a.plot(theta, np.sin(np.radians(theta)), color=S1, lw=1.4, label="ตำแหน่งของชิงช้า หรือ V")
    a.plot(theta, np.cos(np.radians(theta)), color=S2, lw=1.4, label="ความเร็วของชิงช้า หรือ I")
    a.set_ylabel("ชิงช้า", fontsize=8.6, color=INK, fontweight="bold")
    h, lab = a.get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.035), fontsize=7.6)
    state = ["ผ่านจุดต่ำสุด\nเร็วที่สุด", "ขวาสุด\nหยุดชั่วขณะ", "ผ่านจุดต่ำสุด\nเร็วที่สุด", "ซ้ายสุด\nหยุดชั่วขณะ"]
    for k in range(4):
        ax = axs[0, k + 1]
        ax.set_xlim(-1.35, 1.35)
        ax.set_ylim(-1.15, 1.2)
        ax.set_aspect("equal", "box")
        ax.axis("off")
        th = np.radians(90 * k)
        alpha = np.radians(32) * np.sin(th)
        sx, sy = 1.2 * np.sin(alpha), 1.05 - 1.2 * np.cos(alpha)
        ax.plot([-0.35, 0.35], [1.05, 1.05], color=INK2, lw=1.6)
        ax.plot([0, sx], [1.05, sy], color=INK2, lw=0.9)
        ax.plot([sx], [sy], "s", ms=6.5, color=S1)
        speed = np.cos(th)
        if abs(speed) > 0.5:
            d = np.sign(speed) * np.array([np.cos(alpha), np.sin(alpha)]) * 0.75
            ax.annotate("", (sx + d[0], sy + d[1] - 0.18), (sx, sy - 0.18),
                        arrowprops=dict(arrowstyle="-|>", color=S2, lw=1.6, mutation_scale=9))
        ax.text(0, -1.13, state[k], ha="center", va="bottom", fontsize=6.4, color=INK2, linespacing=1.15)
        _frame_no(ax, 0.08, 0.93, k + 1)
    # --- rows 1-2: C (real) and L (simulated)
    for r, (sig, label) in enumerate(((c_sig, "C 100 nF\n(วัดจริง)"), (l_sig, "L 250 mH\n(จำลอง)")), start=1):
        idx = [0, 90, 180, 270]
        a = axs[r, 0]
        a.plot(theta, sig[:, 0], color=S1, lw=1.4)
        a.plot(theta, sig[:, 1], color=S2, lw=1.4)
        a.set_ylabel(label, fontsize=8.4, color=INK, fontweight="bold", linespacing=1.1)
        vstate = ["V = 0 กำลังขึ้น", "V สูงสุด", "V = 0 กำลังลง", "V ต่ำสุด"]
        for k in range(4):
            ax = axs[r, k + 1]
            loop_axes(ax, 1.05)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.plot(sig[:, 0], sig[:, 1], color=BASE, lw=1.0, zorder=1)
            j = idx[k]
            trail = [(j - t) % 360 for t in range(60, -1, -1)]
            ax.plot(sig[trail, 0], sig[trail, 1], color=INK, lw=1.5, zorder=2)
            jb = (j - 12) % 360
            ax.annotate("", (sig[j, 0], sig[j, 1]), (sig[jb, 0], sig[jb, 1]),
                        arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.2, mutation_scale=10), zorder=3)
            ax.plot([sig[j, 0]], [sig[j, 1]], "o", ms=5, color=INK, zorder=4)
            _frame_no(ax, 0.1, 0.9, k + 1)
            ax.set_xlabel(vstate[k], fontsize=6.6, color=INK2, labelpad=2)
            ax.text(1.03, 0.07, "V", fontsize=6.4, color=MUTED, ha="right", va="bottom")
            ax.text(0.07, 1.03, "I", fontsize=6.4, color=MUTED, ha="left", va="top")
    for r in range(3):
        a = axs[r, 0]
        a.set_xlim(0, 360)
        a.set_xticks([0, 90, 180, 270, 360])
        a.set_ylim(-1.25, 1.25)
        a.set_yticks([-1, 0, 1])
        a.axhline(0, color=GRID, lw=0.6, zorder=0)
        for k, m in enumerate((0, 90, 180, 270)):
            a.axvline(m, color=INK2, lw=0.6, ls=(0, (2, 2)), zorder=0)
            _frame_no(a, m, 1.12, k + 1, transform=a.transData)
        if r < 2:
            a.set_xticklabels([])
    axs[2, 0].set_xlabel("มุมของคลื่น V คร่อมชิ้นนั้น (องศา)")
    fig.tight_layout(h_pad=0.9, w_pad=0.35)
    save(fig, "rotation.svg")
    f = dict(zip(features.FEATURE_NAMES, features.extract(c_sig)))
    g = dict(zip(features.FEATURE_NAMES, features.extract(l_sig)))
    return dict(C=(f["signed_area"], f["phaseVI"]), L=(g["signed_area"], g["phaseVI"]), L_at=(lf, lrr), p0=p0)


def fig_ellipse():
    """(ก) a lossless C at |X|/Rr 0.1..10 through synth's own circuit maths (no noise); (ข), (ค) the real
    C 100 nF with an added series or parallel resistor, each against the good one."""
    fig, axs = plt.subplots(1, 3, figsize=(6.9, 2.7))
    g = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
    ramp = ["#a9c8f0", "#6ea1e4", "#2a78d6", "#1d5aa6", "#123d73"]
    styles = ("-", (0, (4, 1.6)), "-", (0, (1.2, 1.2)), "-")
    ax = axs[0]
    loop_axes(ax, 1.1)
    for k, q in enumerate((0.1, 0.5, 1.0, 2.0, 10.0)):
        cap = 1.0 / (2 * np.pi * 1000.0 * q * 1000.0)              # |X| = q·Rr at 1 kHz, Rr 1 kΩ
        v, i = synth._linear_at("C", {"C": cap}, 1000.0, 1000.0, 1.0, g)
        sig = calibrate.calibrate(dict(v=v, i=i, phase=g, A=1.0, Rr=1000.0))
        ax.plot(sig[:, 0], sig[:, 1], color=ramp[k], ls=styles[k], lw=2.3 if q == 1.0 else 1.4, label=f"{q:g}")
    ax.set_title("(ก) C ไม่มีการสูญเสีย (คำนวณ)", fontsize=8.4, loc="left")
    ax.set_xlabel("V / A")
    ax.set_ylabel("I·Rr / A")
    ax.legend(loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=7.4, handlelength=2.4, title="|X| / Rr",
              title_fontsize=7.4)
    out = {}
    _, good, _, gfin = answer_of("2026-11-27_mf1k_C100n_auto.txt")
    out["good"] = (gfin["verdict"], dict(zip(features.FEATURE_NAMES, features.extract(good)))["phaseVI"])
    for ax, (title, f) in zip(axs[1:], (("(ข) ต่อ 988 Ω อนุกรม: ESR สูง", "2026-11-27_1k_C100n_ser_988.txt"),
                                        ("(ค) ต่อ 4.7 kΩ ขนาน: รั่ว", "2026-11-27_mf1k_C100n_par_4.7k.txt"))):
        loop_axes(ax, 1.1)
        _, sig, ml, fin = answer_of(f)
        ax.plot(good[:, 0], good[:, 1], zorder=1, **REF_LINE)
        ax.plot(sig[:, 0], sig[:, 1], color=STATUS_C[fin["verdict"]], lw=1.5, zorder=2)
        status_tag(ax, 0.04, 0.91, fin["verdict"])
        ax.set_title(title, fontsize=8.4, loc="left")
        ax.set_xlabel("V / A")
        out[f] = (fin["verdict"], dict(zip(features.FEATURE_NAMES, features.extract(sig)))["phaseVI"])
    fig.legend([plt.Line2D([], [], **REF_LINE)], ["C 100 nF ดี (ไว้เทียบ)"], loc="upper center",
               bbox_to_anchor=(0.7, 1.0), fontsize=7.4, handlelength=2.6)
    fig.tight_layout(w_pad=1.0)
    save(fig, "ellipse.svg")
    return out


def _diode_loop(vf, n, A, rr, g):
    """Ideal V-I of a diode in series with Rr through synth's own load-line solver: (V_DUT, I)."""
    Is = synth._Is_for_vf(vf, n)
    cur = lambda vd: synth._diode(vd, Is, n)
    vs = A * np.sin(g)
    vd = synth._solve_loadline(vs, rr, cur)
    return vd, cur(vd)[0], cur


def fig_loadline():
    """(ก) the load line at three moments, (ข) the loop it makes against the real 1N4148, (ค) the knee
    against the drive amplitude."""
    raw, _ = real_raw("2026-11-27_1k_D1N4148_fwd.txt")
    real = calibrate.calibrate(raw)
    A, rr = raw["A"], raw["Rr"]
    g = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    best = None                                     # silicon range of synth._nonlinear_ideal, closest to the capture
    for vf in np.linspace(0.55, 0.75, 21):
        for n in np.linspace(1.5, 2.0, 11):
            vd, i, _ = _diode_loop(vf, n, A, rr, g)
            err = np.mean((vd / A - real[:, 0]) ** 2 + (i * rr / A - real[:, 1]) ** 2)
            if best is None or err < best[0]:
                best = (err, vf, n)
    _, vf, n = best
    vd, i, cur = _diode_loop(vf, n, A, rr, g)
    fig, axs = plt.subplots(1, 3, figsize=(6.9, 2.75), gridspec_kw=dict(width_ratios=[1.15, 1, 1]))
    ax = axs[0]
    x = np.linspace(-5.2, 0.85, 600)
    ax.plot(x, cur(x)[0] * 1e3, color=INK, lw=1.6, label="ไดโอด")
    moments = ((270, "phase 270°"), (20, "phase 20°"), (90, "phase 90°"))
    pts = []
    for deg, name in moments:
        vs = A * np.sin(np.radians(deg))
        xd = np.linspace(-5.2, vs, 50)
        ax.plot(xd, (vs - xd) / rr * 1e3, color=S2, lw=0.9, ls=(0, (3, 1.6)))
        v0 = float(synth._solve_loadline(np.array([vs]), rr, cur)[0])
        i0 = float(cur(v0)[0])
        ax.plot([v0], [i0 * 1e3], "o", ms=4.6, color=S2, zorder=4)
        ax.text(v0 + (0.15 if deg == 270 else -0.15), i0 * 1e3 + (-0.3 if deg == 90 else 0.3), name, fontsize=6.9,
                color=INK, ha="left" if deg == 270 else "right", va="top" if deg == 90 else "bottom")
        pts.append((deg, vs, v0, i0))
    ax.set_xlim(-5.2, 1.4)
    ax.set_ylim(-0.6, 5.2)
    ax.axhline(0, color=GRID, lw=0.6, zorder=0)
    ax.axvline(0, color=GRID, lw=0.6, zorder=0)
    ax.set_xlabel("แรงดันคร่อมไดโอด (V)")
    ax.set_ylabel("กระแส (mA)")
    ax.set_title("(ก) จุดทำงาน = ไดโอดตัด load line", fontsize=8.3, loc="left")
    ax.plot([], [], color=S2, lw=0.9, ls=(0, (3, 1.6)), label="load line ของจังหวะนั้น")
    ax.legend(loc="upper left", fontsize=6.6, handlelength=1.8, borderaxespad=0.2)
    ax = axs[1]
    loop_axes(ax, 1.1)
    ax.plot(real[:, 0], real[:, 1], color=PART_RAMP[2], lw=3.8, label="1N4148 วัดจริง")
    ax.plot(vd / A, i * rr / A, color=INK, lw=1.0, ls=(0, (3, 1.8)), label="คำนวณ (สูตรของ synth)")
    for deg, vs, v0, i0 in pts:
        ax.plot([v0 / A], [i0 * rr / A], "o", ms=4.6, color=S2, zorder=4)
        ax.text(v0 / A + 0.07, i0 * rr / A + (0.1 if deg == 270 else 0.0), f"{deg}°", fontsize=6.6, color=INK,
                va="bottom" if deg == 270 else "center")
    ax.text(-0.97, -0.3, "ไบแอสย้อน: I ≈ 0", fontsize=6.8, color=INK2)
    ax.text(0.42, 0.62, f"ไบแอสตรง:\nV/A ค้างราว {pts[2][2] / A:.2f}\n(V ≈ {pts[2][2]:.2f} V)", fontsize=6.8, va="top",
            color=INK2, linespacing=1.15)
    ax.set_title("(ข) รูปมุมฉากของไดโอด", fontsize=8.3, loc="left")
    ax.set_xlabel("V / A")
    ax.set_ylabel("I·Rr / A")
    ax.legend(loc="lower right", fontsize=6.6, handlelength=1.6, borderaxespad=0.2)
    ax = axs[2]
    loop_axes(ax, 1.1)
    knees = {}
    for amp, col, ls in ((A, INK, "-"), (10.0, PART_RAMP[1], (0, (3, 1.6)))):
        vd2, i2, _ = _diode_loop(vf, n, amp, rr, g)
        s2 = np.column_stack([vd2 / amp, i2 * rr / amp])
        knee = float(features.extract(s2)[features.FEATURE_NAMES.index("knee_V")])
        knees[round(amp, 2)] = knee
        ax.plot(s2[:, 0], s2[:, 1], color=col, ls=ls, lw=1.4, label=f"A = {amp:.3g} V: knee_V {knee:.2f}")
    ax.set_title("(ค) ขับแรงขึ้น เข่าเลื่อนเข้าหา 0 (คำนวณ)", fontsize=8.3, loc="left")
    ax.set_xlabel("V / A")
    ax.legend(loc="lower right", fontsize=6.6, handlelength=1.8, borderaxespad=0.2)
    fig.tight_layout(w_pad=0.9)
    save(fig, "loadline.svg")
    return dict(vf=vf, n=n, A=A, rr=rr, pts=pts, knees=knees,
                real_knee=float(features.extract(real)[features.FEATURE_NAMES.index("knee_V")]))


# ------------------------------------------------------------------ gallery: good vs every fault (synth)
FAULT_TH = {"open": "ขาด (open)", "short": "ช็อต (short)", "esr": "ESR สูง", "leak": "รั่ว (leak)",
            "dcr": "DCR สูง", "shorted_turns": "ขดลวดลัด", "reversed": "กลับขั้ว", "degraded": "เสื่อม"}
COMP_TH = {"R": "ตัวต้านทาน", "C": "ตัวเก็บประจุ", "L": "ตัวเหนี่ยวนำ", "D": "ไดโอด", "LED": "LED", "Z": "ซีเนอร์"}


def _si(x, unit):
    for div, pre in ((1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
        if abs(x) >= div * 0.999:
            return f"{x / div:.3g} {pre}{unit}"
    return f"{x:.2g} {unit}"


def gallery_part(comp, fault, seed, A=4.66):
    """The row's good part (fault None) or that same part with one fault, drawn with synth's own functions and
    measured where the tester's ranging takes it, as synth does for training. The same seed gives the same
    value and base loss (synth._draw_linear) or the same Vf, n, Vz (synth._nonlinear_ideal).
    Returns (signature, F, Rr, value)."""
    g = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
    _, drive = synth.draw_drive(np.random.default_rng(seed))
    vs = A * (np.sin(g) + sum(h * np.sin(k * g + ph) for k, h, ph in drive))
    value = np.nan
    if fault == "open":                                          # as synth.generate_ideal
        v, i, rr, F = vs.copy(), np.zeros_like(vs), synth.RR_OPTIONS[-1], synth.DEFAULT_F
    elif fault == "short":
        v, i, rr, F = np.zeros_like(vs), vs / synth.RR_OPTIONS[0], synth.RR_OPTIONS[0], synth.DEFAULT_F
    elif comp in ("R", "C", "L"):
        p, value = synth._draw_linear(comp, fault, np.random.default_rng(seed))
        F, rr = synth.tester_range(lambda f, r: synth._z_linear(comp, p, f))
        v, i = synth._linear_at(comp, p, F, rr, A, g, drive)
    else:
        v, i, rr, F, value = synth._nonlinear_ideal(comp, fault, np.random.default_rng(seed), A, vs)
    raw = synth.board_capture(v, i, rr, F, A, np.random.default_rng(seed + 1))
    return calibrate.calibrate(raw), F, rr, value


def _gallery_seed(comp, start):
    """First seed whose good part and every fault are visible where the tester measures them (synth.visible_at),
    with a silicon diode, a red-to-yellow LED and a mid-range Zener so the rows read like the book's parts."""
    faults = [f for f in synth.FAULTS[comp] if f not in ("open", "short")]
    for seed in range(start, start + 500):
        if comp in ("R", "C", "L"):
            ok = True
            for fault in [None] + faults:
                p, _ = synth._draw_linear(comp, fault, np.random.default_rng(seed))
                F, _ = synth.tester_range(lambda f, r: synth._z_linear(comp, p, f))
                ok = ok and synth.visible_at(comp, fault, synth._z_linear(comp, p, F))
            if ok:
                return seed
        else:
            value = gallery_part(comp, None, seed)[3]
            lo, hi = {"D": (0.55, 0.75), "LED": (1.8, 2.3), "Z": (2.8, 3.3)}[comp]
            if lo <= value <= hi:
                return seed
    raise RuntimeError(comp)


def fig_gallery():
    comps = synth.COMPONENTS
    fig, axs = plt.subplots(len(comps), 5, figsize=(6.9, 8.9))
    rows = {}
    for r, comp in enumerate(comps):
        seed = _gallery_seed(comp, 10 + 40 * r)
        cols = [None] + synth.FAULTS[comp]
        good, gF, grr, value = gallery_part(comp, None, seed)
        unit = {"R": "Ω", "C": "F", "L": "H"}.get(comp)
        vtxt = _si(value, unit) if unit else (f"V$_z$ {value:.1f} V" if comp == "Z" else f"V$_f$ {value:.2f} V")
        rows[comp] = dict(seed=seed, value=value, cells={})
        for c in range(5):
            ax = axs[r, c]
            if c >= len(cols):
                ax.axis("off")
                continue
            loop_axes(ax)
            if cols[c] is None:
                sig, F, rr = good, gF, grr
                ax.plot(sig[:, 0], sig[:, 1], color=GOOD_C, lw=1.4)
                ax.set_title("ดี (good)", fontsize=8.5)
                ax.set_ylabel(f"{COMP_TH[comp]}\n({vtxt})", fontsize=8.4, color=INK, fontweight="bold",
                              linespacing=1.15)
            else:
                sig, F, rr, _ = gallery_part(comp, cols[c], seed)
                ax.plot(good[:, 0], good[:, 1], **REF_LINE)
                ax.plot(sig[:, 0], sig[:, 1], color=BAD_C, lw=1.4)
                ax.set_title(FAULT_TH[cols[c]], fontsize=8.5)
            ax.text(0.97, 0.04, f"{hz(F)} · {rr_name(rr)}", transform=ax.transAxes, ha="right", va="bottom",
                    fontsize=6.3, color=INK2)
            rows[comp]["cells"][cols[c] or "good"] = (F, rr)
            ax.tick_params(labelsize=7.6)
            if r < len(comps) - 1:
                ax.set_xticklabels([])
            if c > 0:
                ax.set_yticklabels([])
    handles = [plt.Line2D([], [], color=GOOD_C, lw=1.4), plt.Line2D([], [], **REF_LINE),
               plt.Line2D([], [], color=BAD_C, lw=1.4)]
    fig.legend(handles, ["ชิ้นดี", "ชิ้นดีของแถวนั้น (ไว้เทียบ)", "ชิ้นเดียวกันที่เสีย (ตามชื่อคอลัมน์)"],
               loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.005))
    fig.supxlabel("V / A  (ตัวเลขมุมขวาล่าง = ความถี่ · ตำแหน่ง Rr ที่เครื่องเลือก)", fontsize=8.5, color=INK2,
                  y=0.005)
    fig.supylabel("I·Rr / A", fontsize=8.5, color=INK2, x=0.0)
    fig.tight_layout(rect=(0.01, 0.01, 1, 0.985), h_pad=0.6, w_pad=0.3)
    save(fig, "gallery.svg")
    return rows


# ------------------------------------------------------------------ real captures
def fig_resample():
    raw, row = real_raw("2026-11-27_mf1k_C100n_auto.txt")
    A, Rr = raw["A"], raw["Rr"]
    vn, iN = raw["v"] / A, raw["i"] * Rr / A
    sig = calibrate.calibrate(raw)
    deg = np.degrees(raw["phase"])
    fig, axs = plt.subplots(1, 3, figsize=(6.9, 2.35), gridspec_kw={"width_ratios": [1.25, 1.25, 1]})
    ax = axs[0]
    ax.scatter(deg, vn, s=1.2, color=S1, lw=0, label="V / A")
    ax.scatter(deg, iN, s=1.2, color=S2, lw=0, label="I·Rr / A")
    ax.set_title(f"(ก) ข้อมูลดิบ {len(deg)} จุด ({len(deg) // 50} รอบ ซ้อนกัน)")
    ax2 = axs[1]
    x = np.arange(360)
    ax2.plot(x, sig[:, 0], color=S1, lw=1.3, label="V / A")
    ax2.plot(x, sig[:, 1], color=S2, lw=1.3, label="I·Rr / A")
    ax2.set_title("(ข) หลังเฉลี่ยลง 360 ช่อง (1 ช่อง/องศา)")
    for a in (ax, ax2):
        a.set_xlim(0, 360)
        a.set_xticks([0, 90, 180, 270, 360])
        a.set_xlabel("drive phase (องศา)")
        a.set_ylim(-1.1, 1.1)
        a.grid(True, axis="y")
    ax2.set_yticklabels([])
    ax2.legend(loc="lower left", fontsize=7.2, handlelength=1.2, borderaxespad=0.2)
    ax3 = axs[2]
    loop_axes(ax3, 1.1)
    ax3.plot(sig[:, 0], sig[:, 1], color=S1, lw=1.4)
    k = 30
    ax3.annotate("", xy=(sig[k + 8, 0], sig[k + 8, 1]), xytext=(sig[k, 0], sig[k, 1]),
                 arrowprops=dict(arrowstyle="-|>", color=INK2, lw=0.9))
    ax3.set_title("(ค) signature 360×2")
    ax3.set_xlabel("V / A")
    ax3.set_ylabel("I·Rr / A")
    fig.tight_layout(w_pad=0.8)
    save(fig, "resample.svg")
    return raw


FEATURE_DIODE = "2026-11-27_1k_D1N4148_fwd.txt"        # the running example's diode (real, 1 kHz, Rr 1k)
FEATURE_C = "2026-11-27_mf1k_C100n_auto.txt"           # the running example's C 100 nF (real, ranged by the tester)


def _off_slope_points(v, i):
    """The points features._off_slope fits its last line to (it ends in _trimmed_slope(v[m], i[m]))."""
    seen = []
    orig = features._trimmed_slope
    features._trimmed_slope = lambda x, y, **k: (seen.append(np.asarray(x).copy()), orig(x, y, **k))[1]
    try:
        val = features._off_slope(v, i)
    finally:
        features._trimmed_slope = orig
    return val, np.isin(v, seen[-1]) if seen else np.zeros_like(v, bool)


def fig_features():
    rawd, _ = real_raw(FEATURE_DIODE)
    s = calibrate.calibrate(rawd)
    v, i = s[:, 0], s[:, 1]
    fd = dict(zip(features.FEATURE_NAMES, features.extract(s)))
    vpk, ipk = np.max(np.abs(v)), np.max(np.abs(i))
    side = features._conducting_side(v, i)
    fig, axs = plt.subplots(1, 3, figsize=(6.9, 2.75), gridspec_kw=dict(width_ratios=[1, 1, 1.15]))
    ax = axs[0]
    loop_axes(ax, 1.1)
    ax.axvspan(-0.2 * vpk, 0.2 * vpk, color=GRID, alpha=0.7, lw=0, zorder=0)
    ax.plot(v, i, color=BASE, lw=1.0, zorder=2)
    on = ((side * v) > 0) & (np.abs(i) > 0.5 * ipk)
    _, off = _off_slope_points(v, i)
    ax.scatter(v[on], i[on], s=8, color=S2, zorder=3, lw=0, label="on_res = %.2f" % fd["on_res"])
    ax.scatter(v[off], i[off], s=5, color=PART_RAMP[0], zorder=3, lw=0, label="off_slope = %.3f" % fd["off_slope"])
    k = int(np.flatnonzero(np.isclose(v, fd["knee_V"]))[0])
    ax.plot([v[k]], [i[k]], "o", ms=6.5, mfc="white", mec=INK, mew=1.4, zorder=4)
    ax.annotate("knee_V = %.2f" % fd["knee_V"], (v[k], i[k]), xytext=(-58, 12), textcoords="offset points",
                fontsize=7.2, color=INK, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.6))
    ax.text(0, -0.98, "แถบเทา: ช่วงของ slope0", ha="center", fontsize=6.9, color=INK2)
    ax.set_title("(ก) ไดโอด 1N4148", fontsize=8.4, loc="left")
    ax.set_xlabel("V / A")
    ax.set_ylabel("I·Rr / A")
    ax.legend(loc="upper left", fontsize=6.7, handletextpad=0.1, borderaxespad=0.2, markerscale=1.5)

    rawc, _ = real_raw(FEATURE_C)
    c = calibrate.calibrate(rawc)
    fc = dict(zip(features.FEATURE_NAMES, features.extract(c)))
    ax = axs[1]
    loop_axes(ax, 1.1)
    ax.fill(c[:, 0], c[:, 1], color=S1, alpha=0.12, lw=0)
    ax.plot(c[:, 0], c[:, 1], color=INK, lw=1.2)
    pts = c - c.mean(0)
    _, sv, vt = np.linalg.svd(pts, full_matrices=False)
    scale = sv / np.sqrt(len(pts) / 2)
    for kk, ls in ((0, "-"), (1, "--")):
        d = vt[kk] * scale[kk]
        ax.plot([-d[0], d[0]], [-d[1], d[1]], color=INK2, lw=1.0, ls=ls)
    ax.text(0.03, 0.97, "signed_area = %+.2f\naspect = %.2f" % (fc["signed_area"], fc["aspect"]),
            transform=ax.transAxes, va="top", fontsize=7.2, color=INK)
    k = 40
    ax.annotate("", xy=(c[k + 10, 0], c[k + 10, 1]), xytext=(c[k, 0], c[k, 1]),
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=0.9))
    ax.set_title("(ข) C 100 nF", fontsize=8.4, loc="left")
    ax.set_xlabel("V / A")

    ax = axs[2]
    deg = np.arange(len(c)) * 360 / len(c)
    for col, y, lab in ((S1, c[:, 0], "V / A"), (S2, c[:, 1], "I·Rr / A")):
        F = np.fft.rfft(y - y.mean())
        fund = 2 / len(y) * np.abs(F[1]) * np.cos(np.radians(deg) + np.angle(F[1]))
        ax.plot(deg, y, color=col, lw=0.7, alpha=0.45)
        ax.plot(deg, fund, color=col, lw=1.6, label=lab)
        pk = deg[np.argmax(fund)]
        ax.axvline(pk, color=col, lw=0.8, ls=":")
    ax.axhline(0, color=GRID, lw=0.6, zorder=0)
    pv = deg[np.argmax(np.cos(np.radians(deg) + np.angle(np.fft.rfft(c[:, 0] - c[:, 0].mean())[1])))]
    pi_ = deg[np.argmax(np.cos(np.radians(deg) + np.angle(np.fft.rfft(c[:, 1] - c[:, 1].mean())[1])))]
    ax.annotate("", xy=(pi_, 0.93), xytext=(pv, 0.93), arrowprops=dict(arrowstyle="<|-|>", color=INK, lw=0.9))
    ax.text((pv + pi_) / 2, 0.99, "phaseVI = %+.0f°" % fc["phaseVI"], ha="center", va="bottom", fontsize=7.2)
    ax.set_xlim(0, 360)
    ax.set_xticks([0, 90, 180, 270, 360])
    ax.set_ylim(-1.1, 1.25)
    ax.set_xlabel("drive phase (องศา)")
    ax.set_title("(ค) C 100 nF: ฮาร์มอนิกที่ 1", fontsize=8.4, loc="left")
    ax.legend(loc="lower left", fontsize=6.8, borderaxespad=0.2, handlelength=1.4)
    fig.tight_layout(w_pad=0.9)
    save(fig, "features.svg")
    return dict(diode=fd, c=fc)


def _health_rf():
    import verify
    return verify._load()["health"]


def fig_importance():
    rf = _health_rf()                     # vi_ml/models: what train.py saved (deterministic, random_state 42)
    imp = rf.feature_importances_
    order = np.argsort(imp)
    names = np.array(features.FEATURE_NAMES)[order]
    fig, ax = plt.subplots(figsize=(4.6, 3.1))
    ax.barh(range(len(imp)), imp[order], color=S1, height=0.62)
    ax.set_yticks(range(len(imp)))
    ax.set_yticklabels(names, fontsize=7.8)
    for k in range(len(imp) - 6, len(imp)):
        ax.text(imp[order][k] + 0.003, k, f"{imp[order][k]:.3f}", va="center", fontsize=7, color=INK2)
    ax.set_xlabel("feature importance (health RF, รวม = 1)")
    ax.grid(True, axis="x")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    save(fig, "importance.svg")
    return dict(zip(features.FEATURE_NAMES, imp))


RF_VOTE_CASES = (("R 1 kΩ", "2026-11-27_mf1k_R1k.txt"),
                 ("1N4148 + 100 Ω", "2026-11-27_mf1k_D1N4148_ser_100.txt"),
                 ("C 100 nF + 470 Ω", "2026-11-27_mf1k_C100n_ser_470.txt"))


def fig_rf():
    """(ก) the top of the forest's first real tree; (ข) how its 300 trees answer three real captures."""
    rf = _health_rf()
    tr = rf.estimators_[0].tree_
    names = features.FEATURE_NAMES
    fig, axs = plt.subplots(1, 2, figsize=(6.9, 3.0), gridspec_kw=dict(width_ratios=[1.35, 1]))
    ax = axs[0]
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.axis("off")

    def frac(node):
        v = tr.value[node][0]
        return v[1] / v.sum()

    leaf = lambda n: tr.children_left[n] == -1
    pos, edges = {0: (5.0, 5.1)}, []
    for p_, dx, y in ((0, 2.5, 3.1),):
        for ch, sx, lab in ((tr.children_left[p_], -1, "ใช่"), (tr.children_right[p_], 1, "ไม่")):
            pos[ch] = (pos[p_][0] + sx * dx, y)
            edges.append((p_, ch, lab))
    for p_ in (tr.children_left[0], tr.children_right[0]):
        if leaf(p_):
            continue
        for ch, sx, lab in ((tr.children_left[p_], -1, "ใช่"), (tr.children_right[p_], 1, "ไม่")):
            pos[ch] = (pos[p_][0] + sx * 1.25, 1.0)
            edges.append((p_, ch, lab))
    for node, (x, y) in pos.items():
        if leaf(node):
            _box(ax, x, y, 2.3, 1.05, "ใบ (จบ)\nFAULTY %.0f %%" % (100 * frac(node)), size=7.4, bold=False,
                 ec=BAD_C if frac(node) > 0.5 else GOOD_C, lw=1.8)
        elif y > 2:
            txt = "%s ≤ %.3g\nFAULTY %.0f %%" % (names[tr.feature[node]], tr.threshold[node], 100 * frac(node))
            _box(ax, x, y, 3.3, 1.05, txt, size=7.6)
        else:
            _box(ax, x, y, 2.3, 1.05, "FAULTY %.0f %%\n(แตกต่ออีก)" % (100 * frac(node)), size=7.4, bold=False)
    for p_, ch, lab in edges:
        (x0, y0), (x1, y1) = pos[p_], pos[ch]
        ax.annotate("", xy=(x1, y1 + 0.55), xytext=(x0, y0 - 0.55),
                    arrowprops=dict(arrowstyle="-|>", color=INK2, lw=0.9))
        ax.text((x0 + x1) / 2 + (-0.25 if x1 < x0 else 0.25), (y0 + y1) / 2, lab, fontsize=7.2, color=INK2,
                ha="right" if x1 < x0 else "left", va="center")
    ax.set_title("(ก) ต้นที่ 1 จาก 300 ต้น: สองชั้นบนสุด (ลึกทั้งหมด %d ชั้น)" % tr.max_depth, fontsize=8.4, loc="left")

    ax = axs[1]
    rng = np.random.default_rng(0)
    out = {}
    for k, (lab, fname) in enumerate(RF_VOTE_CASES):
        raw, _ = real_raw(fname)
        x = features.extract(calibrate.calibrate(raw)).reshape(1, -1)
        per = np.array([t.predict_proba(x)[0][1] for t in rf.estimators_])
        p = float(rf.predict_proba(x)[0][1])
        y = len(RF_VOTE_CASES) - 1 - k
        ax.scatter(per, y + rng.uniform(-0.22, 0.22, len(per)), s=4, color=PART_RAMP[1], lw=0, alpha=0.7)
        ax.plot([p, p], [y - 0.34, y + 0.34], color=INK, lw=2.0)
        ax.text(p, y + 0.38, "เฉลี่ย %.2f" % p, ha="right" if p > 0.9 else ("left" if p < 0.1 else "center"),
                va="bottom", fontsize=7.0)
        out[lab] = dict(p=p, n_faulty_votes=int((per > 0.5).sum()))
    ax.axvspan(0.3, 0.7, color=REV_C, alpha=0.10, lw=0)
    ax.text(0.5, -0.62, "ช่วง REVIEW", ha="center", fontsize=6.9, color=REV_C)
    ax.set_yticks(range(len(RF_VOTE_CASES)))
    ax.set_yticklabels([c[0] for c in RF_VOTE_CASES][::-1], fontsize=7.6)
    ax.set_ylim(-0.75, len(RF_VOTE_CASES) - 0.3)
    ax.set_xlim(-0.03, 1.03)
    ax.set_xlabel("สัดส่วน FAULTY ในใบของแต่ละต้น")
    ax.set_title("(ข) 300 ต้นตอบ capture จริง", fontsize=8.4, loc="left")
    fig.tight_layout(w_pad=0.8)
    save(fig, "rf.svg")
    return dict(root=(names[tr.feature[0]], float(tr.threshold[0])), depth=int(tr.max_depth), votes=out)


MODELS_TXT = os.path.join(HERE, "results/2026-12-18/compare_models.txt")
MODEL_COLS = (("acc", "ความแม่นยำรวม"), ("good", "ของดี → GOOD"), ("Z leak", "ซีเนอร์รั่ว"),
              ("C leak", "C รั่ว"), ("C esr", "C ESR สูง"), ("LED degraded", "LED เสื่อม"))


def read_compare_models(path=MODELS_TXT):
    """The 'unseen synthetic set' table and the real column of vi_ml/compare_models.py's output."""
    lines = open(path, encoding="utf-8").read().splitlines()
    h = next(k for k, ln in enumerate(lines) if ln.strip().startswith("acc ") and "good" in ln)
    head = lines[h]
    keys = ["acc", "mcc", "good", "Z leak", "L shorted_tur", "C esr", "C leak", "L dcr", "D reversed",
            "D degraded", "Z reversed", "LED degraded"]
    rows = {}
    for ln in lines[h + 1:]:
        if not ln.strip():
            break
        name, nums = ln[:24].strip(), ln[24:].split()
        rows[name] = dict(zip(keys, map(float, nums)))
    t = next(k for k, ln in enumerate(lines) if "real right" in ln)
    for ln in lines[t + 1:]:
        if not ln.strip():
            break
        name = ln[:20].strip()
        rows[name]["real"] = ln.split()[-1]
    return rows


def fig_models():
    rows = read_compare_models()
    names = ("RF (train.py)", "Gradient boosting", "SVM (RBF)", "MLP")
    label = {"RF (train.py)": "Random Forest", "Gradient boosting": "Gradient boosting", "SVM (RBF)": "SVM (RBF)",
             "MLP": "MLP"}
    marks = {"RF (train.py)": ("o", INK), "Gradient boosting": ("s", PART_RAMP[1]), "SVM (RBF)": ("D", S1),
             "MLP": ("^", S2)}
    fig, ax = plt.subplots(figsize=(6.4, 2.9))
    n = len(MODEL_COLS)
    y = np.arange(n)[::-1]
    allv = np.array([[100 * rows[m][key] for key, _ in MODEL_COLS] for m in names])
    for r in range(n):
        ax.plot([allv[:, r].min(), allv[:, r].max()], [y[r], y[r]], color=BASE, lw=1.0, zorder=1)
    for k, m in enumerate(names):
        mk, col = marks[m]
        ax.plot(allv[k], y + (k - 1.5) * 0.11, mk, ms=6, color=col, mec="white", mew=0.8,
                label="%s (ของจริง %s)" % (label[m], rows[m]["real"]), zorder=3)
    ax.set_yticks(y)
    ax.set_yticklabels([c[1] for c in MODEL_COLS], fontsize=8.2)
    ax.set_xlim(84, 100.5)
    ax.set_xlabel("% (สูง = ดี) บนข้อมูลจำลอง 7,200 ตัวที่โมเดลไม่เคยเห็น")
    ax.grid(True, axis="x")
    ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(ncol=2, loc="lower center", bbox_to_anchor=(0.4, 1.0), fontsize=7.4, handletextpad=0.2)
    fig.tight_layout()
    save(fig, "models.svg")
    return rows


def fig_kit():
    import eval_real
    rows = [r for r in eval_real.load_labels() if "kit" in r["reference"] and r["health"] == "good"]
    groups = {221.4: (PART_RAMP[2], "ตำแหน่ง 220"), 1022.0: (PART_RAMP[1], "ตำแหน่ง 1k"),
              10290.0: (S1, "ตำแหน่ง 10k"), 101300.0: (PART_RAMP[0], "ตำแหน่ง 100k")}   # rr_ohm as labels.csv holds it
    fig, ax = plt.subplots(figsize=(6.4, 2.7))
    ax.axhspan(-1.5, 1.5, color=GRID, alpha=0.6, lw=0)
    ax.axhline(0, color=BASE, lw=0.7)
    seen = set()
    for r in rows:
        m = re.search(r"multimeter ([0-9.]+)\s*(k?)ohm", r["reference"])
        meter = float(m.group(1)) * (1e3 if m.group(2) == "k" else 1.0)
        raw = eval_real.raw_for(r, 16)
        z = abs(eval_real.lockin_z(raw))
        err = (z / meter - 1) * 100
        rr = float(r["rr_ohm"])
        col, lab = groups[rr]
        ax.plot(meter, err, "o", ms=5.5, color=col, mec="white", mew=0.8,
                label=None if rr in seen else lab)
        seen.add(rr)
    ax.set_xscale("log")
    ax.set_xlim(70, 4.5e5)
    ax.set_ylim(-2.6, 2.6)
    ax.set_xlabel("ค่าจากมัลติมิเตอร์ (Ω, log scale)")
    ax.set_ylabel("บอร์ดอ่านต่างจากมิเตอร์ (%)")
    ax.text(80, -2.35, "แถบเทา: ±1.5 %", fontsize=7.2, color=INK2)
    ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.0), fontsize=7.8)
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    save(fig, "kit.svg")


# ================================================================== chapter 7: auto-range and judge
# status colours GOOD_C, BAD_C, OOR_C, REV_C: top of the file (STYLE.md §6)
C_RAMP = ["#a3b4cc", "#5b7398", "#24344d"]          # capacitors, small -> big (one hue)
L_COL = "#9c6b30"


def rr_name(rr):
    """1000 -> '1k', 220 -> '220', 101300 -> '100k' (the jumper positions by name)."""
    for nominal, name in ((220.0, "220"), (1000.0, "1k"), (10000.0, "10k"), (100000.0, "100k")):
        if abs(rr - nominal) / nominal < 0.05:
            return name
    return f"{rr:g}"


def ohm(x):
    x = abs(x)
    for div, unit in ((1e6, "MΩ"), (1e3, "kΩ"), (1.0, "Ω")):
        if x >= div:
            v = x / div
            return f"{v:.2g} {unit}" if v < 10 else f"{v:.0f} {unit}"
    return f"{x:.2g} Ω"


def hz(f):
    return "1 kHz" if f >= 999 else f"{f:.2g} Hz" if f < 10 else f"{f:.0f} Hz"


def fig_zf():
    """|Z| against frequency for the book's parts, the Rr bands and where synth.auto_range stops."""
    lo, hi = synth.RANGE_BAND
    f = np.logspace(0, 3, 400)
    parts = [("R 1 kΩ", "R", {"R": 1e3}, INK, (1.25, 1000, "bottom")),
             ("C 1 nF", "C", {"C": 1e-9}, C_RAMP[0], (9.0, 1.9e7, "bottom")),
             ("C 100 nF", "C", {"C": 100e-9}, C_RAMP[1], (2.2, 7.5e5, "bottom")),
             ("C 10 µF", "C", {"C": 10e-6}, C_RAMP[2], (1.25, 1.6e4, "bottom")),
             ("L 1 H", "L", {"L": 1.0}, L_COL, (1.25, 8.5, "bottom"))]
    fig, ax = plt.subplots(figsize=(6.6, 4.1))
    for rr in synth.RR_OPTIONS:
        ax.axhspan(lo * rr, hi * rr, color="#ecebe5", lw=0, zorder=0)
        ax.text(1.012, np.sqrt(lo * hi) * rr, f"Rr {rr_name(rr)}", transform=ax.get_yaxis_transform(),
                va="center", ha="left", fontsize=8, color=INK2)
    for ft in synth.TEST_FREQS_HZ:
        ax.axvline(ft, color=BASE, lw=0.5, ls=(0, (2, 2)), zorder=0)
    chosen = {}
    for name, comp, p, col, (tx, ty, va) in parts:
        zf = lambda ff, comp=comp, p=p: synth._z_linear(comp, p, ff)
        ax.plot(f, [abs(zf(ff)) for ff in f], color=col, lw=1.7, zorder=2)
        ax.text(tx, ty, name, color=INK, fontsize=8.2, va=va, ha="left", fontweight="bold")
        F, Rr = synth.auto_range(zf)
        chosen[name] = (F, Rr, abs(zf(F)))
        ax.plot(F, abs(zf(F)), "o", ms=7.5, mfc="white", mec=col, mew=2.0, zorder=5)
    notes = {"C 1 nF": (-9, 6, "right", "bottom"), "L 1 H": (-9, 2, "right", "bottom"),
             "C 10 µF": (-9, -6, "right", "top")}
    for name, (dx, dy, ha, va) in notes.items():
        F, Rr, z = chosen[name]
        ax.annotate(f"{hz(F)} · Rr {rr_name(Rr)}", (F, z), xytext=(dx, dy), textcoords="offset points",
                    ha=ha, va=va, fontsize=7.6, color=INK2)
    F, Rr, z = chosen["R 1 kΩ"]
    ax.annotate(f"R 1 kΩ และ C 100 nF: {hz(F)} · Rr {rr_name(Rr)}", (F, z), xytext=(-9, -5),
                textcoords="offset points", ha="right", va="top", fontsize=7.6, color=INK2)
    ax.annotate("", xy=(140, 5.5e6), xytext=(900, 5.5e6),
                arrowprops=dict(arrowstyle="-|>", color=INK2, lw=0.9))
    ax.text(900, 7.5e6, "ลองความถี่สูงก่อน", ha="right", va="bottom", fontsize=7.6, color=INK2)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(0.85, 1180)
    ax.set_ylim(4, 3e7)
    ax.set_xticks(synth.TEST_FREQS_HZ)
    ax.set_xticklabels(["1k", "333", "91", "30", "9.9", "3", "1"])
    ax.minorticks_off()
    ax.set_yticks([10, 100, 1e3, 1e4, 1e5, 1e6, 1e7])
    ax.set_yticklabels(["10", "100", "1k", "10k", "100k", "1M", "10M"])
    ax.set_xlabel("ความถี่ขับที่บอร์ดมีให้เลือก (Hz)")
    ax.set_ylabel("|Z| ของชิ้นส่วน (Ω)")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    save(fig, "zf.svg")
    for name, (F, Rr, z) in chosen.items():
        print(f"  zf: {name:9} -> {F:.4g} Hz, Rr {Rr:g}, |Z| {z:.4g}, |Z|/Rr {z / Rr:.3f}")


def fig_lockin():
    """Lock-in on a real capture (C 100 nF, 1 kHz, Rr 1k), drawn as multiply-and-average. The arrows
    are checked against autorange.lockin_z, the function the tester runs."""
    import autorange
    # all 16 x 50 rows present: a plain average is exact only with even coverage (lockin_z fits instead)
    raw, _ = real_raw("2026-11-27_1k_C100n.txt")
    ph, v, ib = raw["phase"], raw["v"], raw["i"] * raw["Rr"]       # current shown as node-B volts
    s, c = np.sin(ph), np.cos(ph)
    V = complex(2 * np.mean(v * s), 2 * np.mean(v * c))            # |V| and the angle of V
    I = complex(2 * np.mean(ib * s), 2 * np.mean(ib * c))
    z_fig, z_code = V / I * raw["Rr"], autorange.lockin_z(raw)
    assert abs(z_fig / z_code - 1) < 0.01, (z_fig, z_code)
    deg = np.degrees(ph)
    fig, axs = plt.subplots(2, 3, figsize=(6.9, 4.9))
    ax = axs[0, 0]
    g = np.linspace(0, 360, 361)
    ax.plot(g, abs(V) * np.sin(np.radians(g)), color=MUTED, lw=0.9, ls="--")
    ax.plot(g, abs(V) * np.cos(np.radians(g)), color=MUTED, lw=0.9, ls=":")
    ax.text(200, -1.6, "sin", fontsize=7.2, color=INK2, ha="left", va="center",
            bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none"))
    ax.text(4, abs(V) + 0.15, "cos", fontsize=7.2, color=INK2, ha="left", va="bottom")
    ax.scatter(deg, v, s=1.3, color=S1, lw=0, zorder=3)
    ax.set_title("(ก) V คร่อม C 100 nF + คลื่นอ้างอิง")
    for ax, ref, name, m in ((axs[0, 1], s, "sin", V.real / 2), (axs[0, 2], c, "cos", V.imag / 2)):
        ax.axhline(0, color=GRID, lw=0.6)
        ax.scatter(deg, v * ref, s=1.3, color=S1, lw=0, zorder=3)
        ax.axhline(m, color=INK, lw=1.2, zorder=4)
        ax.text(355, m + (0.12 if m >= 0 else -0.12), f"ค่าเฉลี่ย {m:+.2f} V", ha="right",
                va="bottom" if m >= 0 else "top", fontsize=7.4, color=INK,
                bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.9), zorder=5)
        ax.set_title(f"({'ข' if name == 'sin' else 'ค'}) V × {name} แล้วเฉลี่ย")
    for ax in axs[0]:
        ax.set_xlim(0, 360)
        ax.set_xticks([0, 90, 180, 270, 360])
        ax.set_ylim(-4.6, 4.6)
    axs[0, 1].set_yticklabels([])
    axs[0, 2].set_yticklabels([])
    axs[0, 0].set_ylabel("โวลต์")

    ax = axs[1, 0]                                   # a harmonic times the reference averages to 0
    gr = np.radians(g)
    prod = 0.8 * np.sin(3 * gr + 0.6) * np.sin(gr)
    ax.fill_between(g, prod, 0, where=prod >= 0, color=GRID, lw=0)
    ax.fill_between(g, prod, 0, where=prod < 0, color="#c9c8c0", lw=0)
    ax.plot(g, 0.8 * np.sin(3 * gr + 0.6), color=MUTED, lw=0.8, ls="--", label="ฮาร์มอนิกที่ 3")
    ax.plot(g, prod, color=INK2, lw=1.1, label="× sin")
    ax.axhline(np.mean(prod[:-1]), color=INK, lw=1.2)
    ax.set_title("(ง) ฮาร์มอนิก × sin → 0")
    ax.set_xlim(0, 360)
    ax.set_xticks([0, 90, 180, 270, 360])
    ax.set_ylim(-1, 1)
    ax.legend(loc="lower left", fontsize=6.8, handlelength=1.4, borderaxespad=0.1)
    ax.set_xlabel("เฟสของคลื่นขับ (องศา)")

    ax = axs[1, 1]                                   # noise times the reference shrinks as 1/sqrt(N)
    rng = np.random.default_rng(3)
    sigma = 9 * synth.HW["node_lsb_v"]               # ~9 counts at the node, what the board shows at 1 kHz
    per = 50
    cycles = np.arange(1, 129)
    noise = rng.normal(0, sigma, per * cycles[-1])
    ref = np.tile(np.sin(np.linspace(0, 2 * np.pi, per, endpoint=False)), cycles[-1])
    run = np.cumsum(noise * ref)[per * cycles - 1] / (per * cycles)
    ax.plot(cycles, np.abs(run) * 1e3, color=INK2, lw=1.0, label="noise × sin (เฉลี่ยสะสม)")
    ax.plot(cycles, sigma / np.sqrt(2 * per * cycles) * 1e3, color=MUTED, lw=0.9, ls="--", label="ขนาดที่คาดไว้")
    ax.axvline(autorange.cycles_for(1000), color=BASE, lw=0.8,
               label=f"1 burst ที่ 1 kHz = {autorange.cycles_for(1000)} รอบ")
    ax.set_xscale("log")
    ax.set_xlim(1, 128)
    ax.set_ylim(0, 6.2)
    ax.set_xticks([1, 4, 32, 128])
    ax.set_xticklabels(["1", "4", "32", "128"])
    ax.minorticks_off()
    ax.set_title("(จ) noise × sin → เกือบ 0")
    ax.set_xlabel("จำนวนรอบที่เฉลี่ย")
    ax.set_ylabel("mV")
    ax.legend(loc="upper right", fontsize=6.6, handlelength=1.4, borderaxespad=0.1)

    ax = axs[1, 2]                                   # the two arrows
    lim = 3.8
    ax.axhline(0, color=GRID, lw=0.6)
    ax.axvline(0, color=GRID, lw=0.6)
    for P, col, lab in ((V, S1, f"V  {abs(V):.2f} V"), (I, S2, f"I·Rr  {abs(I):.2f} V")):
        ax.annotate("", xy=(P.real, P.imag), xytext=(0, 0),
                    arrowprops=dict(arrowstyle="-|>", color=col, lw=2.0, mutation_scale=11))
        ax.text(P.real * 1.06, P.imag * 1.06 + (0.25 if col == S2 else -0.35), lab, color=INK, fontsize=7.4,
                ha="center")
    a1, a2 = np.degrees(np.angle(V)), np.degrees(np.angle(I))
    arc = np.radians(np.linspace(a1, a2, 40))
    ax.plot(0.9 * np.cos(arc), 0.9 * np.sin(arc), color=INK2, lw=0.9)
    ax.text(1.0, 0.95, f"{np.degrees(np.angle(z_code)):+.0f}°", fontsize=7.6, color=INK)
    ax.text(lim - 0.1, 0.12, "sin", fontsize=7.0, color=INK2, ha="right", va="bottom")   # the axes:
    ax.text(-0.12, lim - 0.1, "cos", fontsize=7.0, color=INK2, ha="right", va="top")    # 2 x (ข), (ค)
    ax.text(-lim + 0.15, -lim + 0.2, "มุมของ Z = มุม V − มุม I", fontsize=7.0, color=INK, va="bottom")
    ax.set_xlabel(f"พิกัด = 2 × ค่าเฉลี่ยใน (ข) และ (ค)\n"
                  f"|Z| = Rr × {abs(V):.2f} ÷ {abs(I):.2f} = {abs(z_code):.0f} Ω", fontsize=7.6, linespacing=1.3)
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_aspect("equal", "box")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("(ฉ) ลูกศร (phasor) ของ V และ I")
    fig.tight_layout(h_pad=1.0, w_pad=0.6)
    save(fig, "lockin.svg")
    print(f"  lockin: |V| {abs(V):.3f} V, |I|*Rr {abs(I):.3f} V, Z {abs(z_code):.1f} ohm "
          f"{np.degrees(np.angle(z_code)):+.1f} deg (figure {abs(z_fig):.1f}), "
          f"sin-mean {V.real / 2:+.3f}, cos-mean {V.imag / 2:+.3f}")


# The parts of the auto-range map: (name, kind, parameters, seed, Rr the jumper starts on). Losses as the
# board reads real ones: the 1 nF ceramic 1.07 nF + 2 kohm, the 100 nF ceramic 100 nF + 80-96 ohm.
FLOW_PARTS = [("C 1 nF", "C", {"C": 1e-9, "esr": 2e3}, 1, 1000.0),
              ("C 100 nF", "C", {"C": 100e-9, "esr": 90.0}, 1, 1000.0),
              ("C 10 µF", "C", {"C": 10e-6, "esr": 0.1}, 1, 1000.0),
              ("ไดโอด 1N4148", "D", {"Vf": 0.62, "n": 1.8}, 1, 100000.0)]


def flow_run(kind, p, seed, start):
    """One part through autorange.auto_flow (the code the board runs) with every burst taken on synth's
    board model, as hardware/eval_flow.py does. Returns (events, auto_flow's result, judge's answer)."""
    import autorange
    import verify
    rng = np.random.default_rng(seed)
    grid = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
    events = []
    if kind == "D":
        Is = synth._Is_for_vf(p["Vf"], p["n"])
        cur = lambda vd: synth._diode(vd, Is, p["n"])   # noqa: E731
        A_d, _ = synth.draw_drive(rng)

    def capture_at(f, rr):
        if kind == "D":                                   # eval_flow.one_nonlinear
            _, drive = synth.draw_drive(rng)
            vs = A_d * (np.sin(grid) + sum(h * np.sin(k * grid + ph) for k, h, ph in drive))
            i, _ = cur(synth._solve_loadline(vs, rr, cur))
            raw = synth.board_capture(vs - i * rr, i, rr, f, A_d, rng)
        else:                                             # eval_flow.one_part
            A, drive = synth.draw_drive(rng)
            v, i = synth._linear_at(kind, p, f, rr, A, grid, drive)
            raw = synth.board_capture(v, i, rr, f, A, rng)
        z, thd = autorange.lockin_z(raw), autorange.current_thd(raw)
        events.append(dict(kind="read", f=f, rr=rr, z=z, thd=thd, nthd=autorange.noise_thd(raw),
                           nonlin=autorange.is_nonlinear(raw)))
        return None, None, raw, z, thd

    out = autorange.auto_flow(capture_at, start, {r: r for r in synth.RR_OPTIONS},
                              lambda want, now: events.append(dict(kind="move", want=want, now=now)),
                              log=lambda msg: events.append(dict(kind="log", msg=msg)))
    return events, out, autorange.judge(out[2], verify.verify(out[2]))


def _flow_steps(events):
    """Readings, each with what happened between it and the next one (plan / re-plan / jumper move)."""
    steps = []
    for e in events:
        if e["kind"] == "read":
            steps.append(dict(e, plan=None, move=None, why=None))
        elif not steps:
            continue
        elif e["kind"] == "move":
            steps[-1]["move"] = e["want"]
        else:
            m = re.search(r"(?:plan: |-> )([\d.]+) Hz,? with Rr ([\d.e+]+)|-> ([\d.]+) Hz, Rr ([\d.e+]+)", e["msg"])
            if m:
                f_, rr_ = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
                steps[-1]["plan"] = (float(f_), float(rr_))
            if "re-plan" in e["msg"]:
                steps[-1]["why"] = "replan"
            elif "looks like a short" in e["msg"]:
                steps[-1]["why"] = "short"
            elif "harmonics show" in e["msg"]:
                steps[-1]["why"] = "diode"
    return steps


def fig_flow():
    import autorange
    lo, hi = synth.RANGE_BAND
    fig, ax = plt.subplots(figsize=(6.9, 5.3))
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.15, len(FLOW_PARTS) * 1.32 - 0.1)
    ax.axis("off")
    x0, dx = 2.25, 2.4
    vcol = {"GOOD": GOOD_C, "FAULTY": BAD_C, "OUT_OF_RANGE": OOR_C, "REVIEW": REV_C}
    summary = []
    for row, (name, kind, p, seed, start) in enumerate(FLOW_PARTS):
        events, out, final = flow_run(kind, p, seed, start)
        steps = _flow_steps(events)
        y = (len(FLOW_PARTS) - 1 - row) * 1.32 + 0.55
        xs = [x0 + k * dx for k in range(len(steps))]
        xv = xs[-1] + 1.9
        ax.plot([xs[0], xv - 0.55], [y, y], color=BASE, lw=2.2, zorder=1, solid_capstyle="round")
        ax.text(0.05, y + 0.12, name, fontsize=9.2, fontweight="bold", va="center")
        ax.text(0.05, y - 0.17, f"jumper อยู่ที่ Rr {rr_name(start)}", fontsize=7.4, color=INK2, va="center")
        moves = 0
        for k, (st, x) in enumerate(zip(steps, xs)):
            ratio = abs(st["z"]) / st["rr"]
            inband = lo <= ratio <= hi
            ec = INK if st["nonlin"] else (GOOD_C if inband else OOR_C)
            ax.plot(x, y, "o", ms=15, mfc="white", mec=ec, mew=2.2, zorder=4)
            ax.text(x, y, str(k + 1), ha="center", va="center", fontsize=8, fontweight="bold", zorder=5)
            ax.text(x, y + 0.27, f"{hz(st['f'])} · Rr {rr_name(st['rr'])}", ha="center", fontsize=7.6,
                    fontweight="bold")
            lines = [f"|Z| {ohm(st['z'])}"]
            if st["nonlin"]:
                lines.append(f"ฮาร์มอนิก {st['thd']:.2f} → ไดโอด")
            else:
                lines.append(f"|Z|/Rr {ratio:.0f} " if ratio >= 10 else f"|Z|/Rr {ratio:.2g} ")
                lines[-1] += "ในช่วง" if inband else "นอกช่วง"
                if st["thd"] > autorange.NONLINEAR_THD:
                    lines.append(f"ฮาร์มอนิก {st['thd']:.2f} ≈ noise {st['nthd']:.2f}")
            ax.text(x, y - 0.25, "\n".join(lines), ha="center", va="top", fontsize=6.9, color=INK2,
                    linespacing=1.25)
            # what happens on the way to the next station
            nxt = xs[k + 1] if k + 1 < len(xs) else xv - 0.55
            mid = (x + nxt) / 2
            label = {"replan": "วางแผนใหม่", "short": "ดูเหมือนช็อต: ลอง 1 Hz"}.get(st["why"], "แผน")
            if st["plan"] and k + 1 < len(xs):
                label += f" → {hz(st['plan'][0])} · {rr_name(st['plan'][1])}"
            elif st["plan"]:
                label += " = ที่เดิม"
            if st["plan"]:
                ax.text(mid, y + 0.06, label, ha="center", va="bottom", fontsize=6.7, color=INK, zorder=2.5,
                        bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none"))
            if st["move"]:
                moves += 1
                ax.text(mid, y - 0.08, f"ย้าย jumper\n→ {rr_name(st['move'])}", ha="center", va="top",
                        fontsize=6.7, color="#8a5a00", linespacing=1.15,
                        bbox=dict(boxstyle="round,pad=0.15", fc="#fff4d6", ec="none"))
        v = final["verdict"]
        ax.add_patch(matplotlib.patches.FancyBboxPatch((xv - 0.55, y - 0.2), 1.25, 0.4,
                     boxstyle="round,pad=0.02,rounding_size=0.08", fc="white", ec=vcol[v], lw=1.8, zorder=3))
        ax.text(xv + 0.07, y, f"judge\n{v}", ha="center", va="center", fontsize=7.4, fontweight="bold",
                color=INK, zorder=4, linespacing=1.1)
        last = steps[-1]
        m = re.match(r"([RCL]) = ([-\d.e+]+) (\w*)", autorange.describe(last["z"], last["f"], last["rr"]))
        num, unit = float(m.group(2)), m.group(3).replace("ohm", "Ω")
        if unit == "nF" and num >= 1000:
            num, unit = num / 1000, "µF"
        value = "ไดโอด" if out[7] else f"{m.group(1)} {num:.3g} {unit}"
        ax.text(xv + 0.07, y - 0.27, f"{value}\nburst {len(steps)} · ย้าย jumper {moves}", ha="center", va="top",
                fontsize=6.7, color=INK2, linespacing=1.25)
        summary.append(f"{name}: " + " | ".join(
            f"{st['f']:.4g} Hz Rr {st['rr']:g} |Z| {abs(st['z']):.4g} r {abs(st['z']) / st['rr']:.3g} "
            f"thd {st['thd']:.2f}/{st['nthd']:.2f}{' NL' if st['nonlin'] else ''}"
            f"{' plan ' + str(st['plan']) if st['plan'] else ''}{' move ' + str(st['move']) if st['move'] else ''}"
            f"{' ' + st['why'] if st['why'] else ''}" for st in steps) + f" => {v} ({final['range']})")
    handles = [plt.Line2D([], [], marker="o", ls="", ms=8, mfc="white", mec=col, mew=2)
               for col in (GOOD_C, OOR_C, INK)]
    ax.legend(handles, [f"|Z|/Rr ใน {lo:g}–{hi:g}", "นอกช่วง: ต้องไปต่อ", "ไดโอด (มีฮาร์มอนิก)"],
              loc="upper center", bbox_to_anchor=(0.5, 1.03), ncol=3, fontsize=7.6, handletextpad=0.3)
    save(fig, "flow.svg")
    for line in summary:
        print("  flow:", line)
    # how often a 10 uF needs more than the first plan (the noise of the 1 kHz probe at Rr 1k)
    name, kind, p, _, start = FLOW_PARTS[2]
    paths = collections.Counter()
    for seed in range(200):
        events, _, final = flow_run(kind, p, seed, start)
        paths[len([e for e in events if e["kind"] == "read"])] += 1
    print(f"  flow: {name} over 200 seeds, bursts per part: {dict(sorted(paths.items()))}")


def _box(ax, x, y, w, h, text, ec=INK, fc="white", bold=True, size=8.2, lw=1.3):
    ax.add_patch(matplotlib.patches.FancyBboxPatch((x - w / 2, y - h / 2), w, h,
                 boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec=ec, lw=lw, zorder=2))
    first, *rest = text.split("\n")
    if rest:
        ax.text(x, y + 0.13, first, ha="center", va="bottom", fontsize=size,
                fontweight="bold" if bold else "normal", zorder=3)
        ax.text(x, y + 0.05, "\n".join(rest), ha="center", va="top", fontsize=size - 0.6, color=INK2, zorder=3,
                linespacing=1.25)
    else:
        ax.text(x, y, first, ha="center", va="center", fontsize=size, fontweight="bold" if bold else "normal",
                zorder=3)


def _arrow(ax, xy0, xy1, label=None, lpos=0.5, side="right"):
    ax.annotate("", xy=xy1, xytext=xy0, arrowprops=dict(arrowstyle="-|>", color=INK2, lw=1.0,
                                                        shrinkA=0, shrinkB=0), zorder=1)
    if label:
        lx = xy0[0] + (xy1[0] - xy0[0]) * lpos
        ly = xy0[1] + (xy1[1] - xy0[1]) * lpos
        off = (0.1, 0) if side == "right" else (0, 0.07)
        ax.text(lx + off[0], ly + off[1], label, fontsize=7.4, color=INK2,
                ha="left" if side == "right" else "center", va="center" if side == "right" else "bottom")


def fig_judge():
    """autorange.judge as a vertical decision chart; thresholds read from the code, examples from real
    captures (judge on each, with the trained models)."""
    import autorange
    import verify

    def on(fname):
        raw, _ = real_raw(fname)
        ml = verify.verify(raw)
        return raw, ml, autorange.judge(raw, ml)
    ex = {k: on(f) for k, f in (("open", "2026-11-27_1k_open.txt"), ("short", "2026-11-27_mf1k_short.txt"),
                                ("diode", "2026-11-27_1k_D1N4148_fwd.txt"), ("rev", "2026-11-27_1k_D1N4148_rev.txt"),
                                ("r1m", "2026-11-27_mf1k_R1M.txt"), ("r1k", "2026-11-27_mf1k_R1k.txt"),
                                ("c100n", "2026-11-27_mf1k_C100n_auto.txt"))}
    lo, hi = verify.REVIEW_BAND
    fig, ax = plt.subplots(figsize=(6.6, 7.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0.2, 13.2)
    ax.axis("off")
    xq, wq, xe, we, h = 3.55, 5.0, 8.35, 3.0, 1.05
    xg, xf = xq - 1.55, xq + 1.55                     # GOOD and FAULTY at the bottom
    ys = dict(start=12.45, q1=10.8, q2=9.1, q3=7.4, q4=5.7, m=3.9, end=1.55)
    _box(ax, xq, ys["start"], wq, 0.95, "burst ที่จุดที่ auto-range เลือก\n+ คำตัดสินของโมเดล (GOOD/FAULTY และ p_faulty)",
         fc="#f4f4f1")
    _box(ax, xq, ys["q1"], wq, h, f"1. มีกระแสให้วัดไหม\nSNR < {autorange.MIN_SNR:g}   หรือ   |Z| > {autorange.OPEN_OHM / 1e6:g} MΩ ?")
    _box(ax, xq, ys["q2"], wq, h, "2. เป็นไดโอด / LED / ซีเนอร์ไหม\n"
         f"ฮาร์มอนิก > {autorange.NONLINEAR_THD:g}   และ   > {autorange.NOISE_THD_FACTOR:g} เท่าของ noise ?")
    _box(ax, xq, ys["q3"], wq, h, "3. ช็อตไหม\n"
         f"|Z| < max({autorange.SHORT_OHM:g} Ω, {autorange.SHORT_OF_RR * 100:g} % ของ Rr) ?")
    _box(ax, xq, ys["q4"], wq, h, "4. อยู่ในช่วงที่โมเดลเคยเห็นไหม\n"
         f"|Z|/Rr < {autorange.RATIO_LO:g}   หรือ   > {autorange.RATIO_HI:g} ?")
    _box(ax, xq, ys["m"], wq, h, f"5. ใช้คำตัดสินของโมเดล\nโมเดลลังเลไหม: p_faulty อยู่ใน {lo:g}–{hi:g} ?", ec=S1, fc="#f3f7fd")
    # exits on the right
    _box(ax, xe, ys["q1"], we, 0.8, "FAULTY\nวงจรเปิด (open)", ec=BAD_C, fc="#fbeef0")
    _box(ax, xe, ys["q2"], we, 0.8, "ข้ามไปข้อ 5\nวัดที่ 1 kHz · Rr 1k อยู่แล้ว", ec=S1, fc="#f3f7fd")
    _box(ax, xe, ys["q3"], we, 0.8, "FAULTY\nช็อต (short)", ec=BAD_C, fc="#fbeef0")
    _box(ax, xe, ys["q4"], we, 0.8, "OUT_OF_RANGE\nบอกค่าที่วัด + ควรทำอะไรต่อ", ec=OOR_C, fc="#fff6e0")
    _box(ax, xe, ys["m"], we, 0.8, "REVIEW\nให้คนตรวจชิ้นนี้ด้วยมือ", ec=REV_C, fc="#f3effb")
    _box(ax, xg, ys["end"], 2.7, 0.8, f"GOOD\np_faulty < {lo:g}", ec=GOOD_C, fc="#eaf7f1")
    _box(ax, xf, ys["end"], 2.7, 0.8, f"FAULTY\np_faulty ≥ {hi:g}", ec=BAD_C, fc="#fbeef0")
    # arrows down ("no") and right ("yes")
    order = ["start", "q1", "q2", "q3", "q4", "m"]
    for a, b in zip(order, order[1:]):
        top = ys[a] - (0.95 if a == "start" else h) / 2
        _arrow(ax, (xq, top), (xq, ys[b] + h / 2), None if a == "start" else "ไม่")
    for q in ("q1", "q2", "q3", "q4", "m"):
        _arrow(ax, (xq + wq / 2, ys[q]), (xe - we / 2, ys[q]), "ใช่", lpos=0.35, side="top")
    for xb in (xg, xf):
        _arrow(ax, (xb, ys["m"] - h / 2), (xb, ys["end"] + 0.4))
    ax.text(xq, (ys["m"] - h / 2 + ys["end"] + 0.4) / 2, "ไม่", fontsize=7.4, color=INK2, ha="center", va="center")
    # examples from real captures, computed here
    raw, ml, fin = ex["open"]
    note = dict(fontsize=6.7, color=INK2, ha="center", va="top", linespacing=1.2)
    ax.text(xe, ys["q1"] - 0.47, f"socket เปล่า: SNR {fin['snr']:.1f}", **note)
    raw, ml, fin = ex["short"]
    ax.text(xe, ys["q3"] - 0.47, f"สายลัดวงจร: |Z| {fin['z_ohm']:.1f} Ω", **note)
    raw, ml, fin = ex["r1m"]
    ax.text(xe, ys["q4"] - 0.47, f"R 1 MΩ ที่ Rr 100k: |Z|/Rr {fin['ratio']:.1f}", **note)
    raw, ml, fin = ex["diode"]
    ratio = autorange.current_thd(raw) / autorange.noise_thd(raw)
    ax.text(xe, ys["q2"] - 0.47, f"1N4148: ฮาร์มอนิก {autorange.current_thd(raw):.2f} = {ratio:.0f} เท่าของ noise", **note)
    r1k, rev = ex["r1k"], ex["rev"]
    ax.text(xg, ys["end"] - 0.47, f"R 1 kΩ: p_faulty {verify.p_faulty(r1k[1]):.2f}", **note)
    ax.text(xf, ys["end"] - 0.47, f"1N4148 กลับขั้ว: p_faulty {verify.p_faulty(rev[1]):.2f}", **note)
    save(fig, "judge.svg")
    for k, (raw, ml, fin) in ex.items():
        print(f"  judge: {k:6} {fin['verdict']:12} {fin['range']:9} |Z| {fin['z_ohm']:.4g} ratio {fin['ratio']:.3g} "
              f"snr {fin['snr']:.1f} p_faulty {verify.p_faulty(ml):.2f}")


def fig_autoflow():
    """autorange.auto_flow + synth.tester_range as one vertical chart: the steps every part takes before
    judge. Thresholds are read from the code (the 1 Hz factor and the re-plan limit from tester_range)."""
    import inspect
    import autorange
    src = inspect.getsource(synth.tester_range)
    opens = float(re.search(r"abs\(z_low\) > ([\d.]+) \* abs\(z\)", src).group(1))
    replans = inspect.signature(synth.tester_range).parameters["replans"].default
    lo_b, hi_b = synth.RANGE_BAND
    rr0, f_low = rr_name(synth.RR_OPTIONS[0]), hz(synth.TEST_FREQS_HZ[-1])
    one_k = f"{hz(synth.DEFAULT_F)} · Rr {rr_name(synth.DEFAULT_RR)}"
    fig, ax = plt.subplots(figsize=(6.8, 8.6))
    ax.set_xlim(0, 10.45)
    ax.set_ylim(0.15, 15.0)
    ax.axis("off")
    xq, wq, xe, we, h = 3.55, 5.0, 8.4, 3.05, 1.05
    ys = dict(start=14.35, q1=12.75, q2=11.0, b3=9.3, b4=7.75, q5=6.1, q6=4.35, end=2.6)
    _box(ax, xq, ys["start"], wq, 0.8, "เสียบชิ้นส่วน\njumper อยู่ตำแหน่งไหนก็ได้ (เครื่องจำตำแหน่งล่าสุด)", fc="#f4f4f1")
    _box(ax, xq, ys["q1"], wq, h, f"1. burst แรก: {hz(1000)} · Rr ที่ jumper อยู่\n"
         f"ต้องวัดใหม่ไหม: jumper ไม่อยู่ที่ {rr_name(synth.DEFAULT_RR)} และค่าไม่สะอาด ?")
    _box(ax, xq, ys["q2"], wq, h, "2. เป็นไดโอด / LED / ซีเนอร์ไหม\n"
         f"ฮาร์มอนิก > {autorange.NONLINEAR_THD:g}   และ   > {autorange.NOISE_THD_FACTOR:g} เท่าของ noise ?")
    _box(ax, xq, ys["b3"], wq, h, "3. วางแผน\nแบบจำลอง Z(f) จากค่าที่อ่านได้ → auto_range")
    _box(ax, xq, ys["b4"], wq, h, "4. ไปจุดตามแผน แล้ววัด\nย้าย jumper ถ้า Rr ตามแผนต่างจากที่เสียบอยู่")
    _box(ax, xq, ys["q5"], wq, h, "5. ดูเหมือนช็อตไหม\n"
         f"อยู่ที่ Rr {rr0} แล้ว และ |Z|/Rr < {synth.SHORT_RATIO:g} ?")
    _box(ax, xq, ys["q6"], wq, h, "6. ยังนอกช่วงไหม\n"
         f"|Z|/Rr นอก {lo_b:g}–{hi_b:g}   และไม่ใช่ R ?")
    _box(ax, xq, ys["end"], wq, h, "7. burst สุดท้าย\nส่งเข้าโมเดล แล้วให้ judge ตัดสิน", ec=S1, fc="#f3f7fd")
    # exits on the right
    _box(ax, xe, ys["q1"], we, 0.86, f"ย้าย jumper ไป {rr_name(synth.DEFAULT_RR)}\nแล้ววัดที่ {hz(1000)} ใหม่", ec=OOR_C, fc="#fff6e0")
    _box(ax, xe, ys["q2"], we, 0.86, f"วัดที่ {one_k}\nburst นั้นไปข้อ 7 เลย", ec=S1, fc="#f3f7fd")
    _box(ax, xe, ys["q5"] - 0.1, we, 1.4, f"วัดเพิ่มที่ {f_low}\n|Z| ขึ้นเกิน {opens:g} เท่า = C ค่าใหญ่\nวางแผนใหม่ แล้ววัดที่จุดใหม่",
         fc="#f4f4f1")
    _box(ax, xe, ys["q6"], we, 0.86, "วางแผนใหม่จากค่าล่าสุด\n"
         f"แล้วกลับไปข้อ 4 (ไม่เกิน {replans} ครั้ง)", fc="#f4f4f1")
    # main column: down = "ไม่"
    order = ["start", "q1", "q2", "b3", "b4", "q5", "q6", "end"]
    asks = {"q1", "q2", "q5", "q6"}
    for a, b in zip(order, order[1:]):
        top = ys[a] - (0.8 if a == "start" else h) / 2
        _arrow(ax, (xq, top), (xq, ys[b] + h / 2), "ไม่" if a in asks else None,
               lpos=0.25 if a in ("q1", "q5") else 0.62)
    for q in asks:
        _arrow(ax, (xq + wq / 2, ys[q]), (xe - we / 2, ys[q]), "ใช่", lpos=0.35, side="top")
    # the re-taken burst and the 1 Hz check rejoin the column; a re-plan goes back to step 4
    for q, nxt, bh, dy in (("q1", "q2", 0.86, 0), ("q5", "q6", 1.4, -0.1)):
        ym = ys[nxt] + h / 2 + 0.17
        ax.plot([xe, xe], [ys[q] + dy - bh / 2, ym], color=INK2, lw=1.0, zorder=1)
        _arrow(ax, (xe, ym), (xq + 0.06, ym))
    xr = xe + we / 2 + 0.3
    ax.plot([xe + we / 2, xr, xr], [ys["q6"], ys["q6"], ys["b4"]], color=INK2, lw=1.0, zorder=1)
    _arrow(ax, (xr, ys["b4"]), (xq + wq / 2, ys["b4"]))
    ax.text(xq - wq / 2, 1.45, "burst ไหนก็ตาม รวม burst แรก ถ้าเห็นฮาร์มอนิกแบบไดโอด ไปทางขวาของข้อ 2 ทันที\n"
            f"ถ้าเห็นตอน |Z|/Rr > {autorange.RATIO_HI:g} (กระแสน้อย) ฮาร์มอนิกต้องเห็นซ้ำที่ {one_k} ด้วย"
            "\nไม่อย่างนั้นวางแผนต่อแบบ R, C, L",
            fontsize=7.0, color=INK2, ha="left", va="top", linespacing=1.3)
    save(fig, "autoflow.svg")
    print(f"  autoflow: clean = |Z|/Rr in {lo_b:g}-{hi_b:g} and harmonics <= {autorange.LINEAR_THD_MAX:g}; "
          f"short check x{opens:g} at {f_low}; re-plans {replans}")


# ================================================================== chapter 3: the Case 1 front end
DAC_V_PER_COUNT = 1.624 / 128          # measured: DAC code 128 -> 1.624 V at GPIO25 (docs/CASE1_WIRING.md step 4)
DIFF_R = dict(R1=10.05e3, R2=10.21e3, R3=49.73e3, R4=9.80e3, R5=50.28e3, R6=10.20e3, VREF=1.676)   # measured


def _front():
    import reader
    return reader.FrontEnd.case1()


def fig_ampdiv():
    """A 1N4148 with Rr 1k driven straight from the DAC (never negative) and through ch A (±4.66 V), and the
    same loop after the return dividers (what the ADC pins see)."""
    fe = _front()
    g = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    rr = 1022.0
    vf, n = 0.64, 2.0                                   # the synth diode closest to the real 1N4148 (fig_loadline)
    lo, hi = (132 - 63) * DAC_V_PER_COUNT, (132 + 63) * DAC_V_PER_COUNT
    out = dict(dac=(lo, hi))
    fig, axs = plt.subplots(1, 3, figsize=(6.9, 2.55))
    for ax, (title, vs) in zip(axs[:2], (("(ก) ขับจาก DAC ตรงๆ", (lo + hi) / 2 + (hi - lo) / 2 * np.sin(g)),
                                         ("(ข) ผ่าน ch A: ±4.66 V", 4.66 * np.sin(g)))):
        Is = synth._Is_for_vf(vf, n)
        cur = lambda vd: synth._diode(vd, Is, n)
        vd = synth._solve_loadline(vs, rr, cur)
        i = cur(vd)[0]
        ax.axhline(0, color=GRID, lw=0.6, zorder=0)
        ax.axvline(0, color=GRID, lw=0.6, zorder=0)
        ax.plot(vd, i * 1e3, color=INK, lw=1.6)
        ax.set_xlim(-5.2, 1.6)
        ax.set_ylim(-0.6, 4.6)
        ax.set_xlabel("แรงดันคร่อมไดโอด (V)")
        ax.set_title(title, fontsize=8.4, loc="left")
        out[title] = (float(vd.min()), float(vd.max()), float(i.min() * 1e3), float(i.max() * 1e3))
    axs[0].set_ylabel("กระแส (mA)")
    axs[0].text(-4.9, 2.2, "ไม่มีฝั่งย้อน:\nDAC ออกได้แค่\n%.2f–%.2f V" % (lo, hi), fontsize=7.0, color=INK2, linespacing=1.2)
    # (ค) the loop of (ข) at the ADC pins: pin = gain·node + offset on each channel
    Is = synth._Is_for_vf(vf, n)
    cur = lambda vd: synth._diode(vd, Is, n)
    vs = 4.66 * np.sin(g)
    vd = synth._solve_loadline(vs, rr, cur)
    vb = cur(vd)[0] * rr
    pa = fe.gain_of("a") * vs + fe.offset_of("a")
    pb = fe.gain_of("b") * vb + fe.offset_of("b")
    ax = axs[2]
    ax.axhline(0, color=GRID, lw=0.6, zorder=0)
    ax.axvline(0, color=GRID, lw=0.6, zorder=0)
    x = (pa - fe.offset_of("a")) - (pb - fe.offset_of("b"))
    y = pb - fe.offset_of("b")
    ax.plot(x * 1e3, y * 1e3, color=INK, lw=1.6)
    ax.set_xlim(-5.2 * 88.4, 1.6 * 88.4)
    ax.set_ylim(-0.6 * 88.4 * 1.022, 4.6 * 88.4 * 1.022)
    ax.set_xlabel("ขา A − ขา B (mV)")
    ax.set_ylabel("ขา B (mV)", labelpad=1)
    ax.set_title("(ค) ที่ขา ADC หลัง divider", fontsize=8.4, loc="left")
    out["pins"] = (float(pa.min()), float(pa.max()), float(pb.min()), float(pb.max()))
    fig.tight_layout(w_pad=1.0)
    save(fig, "ampdiv.svg")
    return out


def _res_box(ax, x0, y0, x1, y1, label, vertical=False):
    w = 0.32
    if vertical:
        ax.add_patch(plt.Rectangle((x0 - w / 2, y0), w, y1 - y0, fc="white", ec=INK, lw=1.1, zorder=3))
        ax.text(x0 + 0.3, (y0 + y1) / 2, label, fontsize=7.4, va="center", ha="left", color=INK)
    else:
        ax.add_patch(plt.Rectangle((x0, y0 - w / 2), x1 - x0, w, fc="white", ec=INK, lw=1.1, zorder=3))
        ax.text((x0 + x1) / 2, y0 + 0.3, label, fontsize=7.4, ha="center", va="bottom", color=INK)


def fig_diffamp():
    """ch A step by step for one DAC value (2.0 V), with the measured resistors."""
    r = DIFF_R
    rf, rg = r["R3"] + r["R4"], r["R5"] + r["R6"]
    dac = 2.0
    vp = r["VREF"] * rg / (r["R2"] + rg)
    i1 = (dac - vp) / r["R1"]
    va = vp - i1 * rf
    fig, ax = plt.subplots(figsize=(6.9, 3.0))
    ax.set_xlim(0, 13.2)
    ax.set_ylim(0.6, 7.3)
    ax.axis("off")
    W = dict(color=INK2, lw=1.1, solid_capstyle="round")
    ax.plot([1.0, 1.7], [4.6, 4.6], **W)                     # DAC -> R1
    ax.plot([3.5, 4.7, 5.3], [4.6, 4.6, 4.6], **W)           # R1 -> - pin
    ax.plot([1.0, 1.7], [3.4, 3.4], **W)                     # V_REF -> R2
    ax.plot([3.5, 4.7, 5.3], [3.4, 3.4, 3.4], **W)           # R2 -> + pin
    ax.plot([4.7, 4.7], [3.4, 2.75], **W)                    # + pin -> R5+R6
    ax.plot([4.7, 4.7], [1.55, 1.2], **W)
    ax.plot([4.4, 5.0], [1.2, 1.2], **W)
    ax.plot([4.52, 4.88], [1.02, 1.02], **W)
    ax.text(5.15, 1.1, "GND", fontsize=7.0, color=INK2, va="center")
    ax.plot([4.7, 4.7, 5.6], [4.6, 6.2, 6.2], **W)           # - pin -> Rf
    ax.plot([7.6, 8.4, 8.4], [6.2, 6.2, 4.0], **W)           # Rf -> output
    ax.add_patch(plt.Polygon([(5.3, 5.2), (5.3, 2.8), (7.6, 4.0)], closed=True, fc="white", ec=INK, lw=1.2, zorder=3))
    ax.text(5.45, 4.6, "−", fontsize=10, va="center", zorder=4)
    ax.text(5.45, 3.4, "+", fontsize=9, va="center", zorder=4)
    ax.text(6.15, 4.0, "ch A", fontsize=7.6, va="center", zorder=4)
    ax.plot([7.6, 9.4], [4.0, 4.0], **W)
    _res_box(ax, 1.7, 4.6, 3.5, 4.6, "R1 10.05k")
    _res_box(ax, 1.7, 3.4, 3.5, 3.4, "R2 10.21k")
    _res_box(ax, 5.6, 6.2, 7.6, 6.2, "Rf = R3 + R4 = 59.53k")
    _res_box(ax, 4.7, 1.55, 4.7, 2.75, "R5 + R6\n60.5k", vertical=True)
    for x, y, col in ((1.0, 4.6, INK), (1.0, 3.4, INK), (4.7, 4.6, INK), (4.7, 3.4, INK), (9.4, 4.0, S1)):
        ax.plot([x], [y], "o", ms=4.5, color=col, zorder=5)
    ax.text(0.9, 4.6, "DAC\n%.1f V" % dac, ha="right", va="center", fontsize=7.6, linespacing=1.15)
    ax.text(0.9, 3.4, "V$_{REF}$\n%.2f V" % r["VREF"], ha="right", va="center", fontsize=7.6, linespacing=1.15)
    ax.text(9.55, 4.0, "node A\n%.2f V" % va, ha="left", va="center", fontsize=8.0, color=S1, fontweight="bold",
            linespacing=1.15)
    steps = ((4.3, 2.95, 1, "%.2f V" % vp, "left"), (4.3, 5.05, 2, "%.2f V" % vp, "left"),
             (1.85, 5.4, 3, "%.0f µA →" % (i1 * 1e6), "right"), (8.85, 6.2, 4, "ตก %.2f V" % (i1 * rf), "right"),
             (9.75, 4.75, 5, "", "right"))
    for x, y, k, txt, side in steps:
        _frame_no(ax, x, y, k, transform=ax.transData)
        if txt:
            ax.text(x + (0.25 if side == "right" else -0.25), y, txt, fontsize=7.4, va="center", color=INK,
                    ha="left" if side == "right" else "right")
    lines = ["1. ขา + : V$_{REF}$ ผ่าน R2 กับ R5+R6 = %.2f V" % vp,
             "2. ขา − เท่าขา + (virtual short)",
             "3. กระแสผ่าน R1 = (%.1f − %.2f) / 10.05k" % (dac, vp),
             "4. กระแสเดียวกันไหลผ่าน Rf ตก %.2f V" % (i1 * rf),
             "5. node A = %.2f − %.2f = %.2f V" % (vp, i1 * rf, va)]
    ax.text(9.5, 2.9, "\n".join(lines), fontsize=7.0, va="top", ha="left", color=INK2, linespacing=1.45)
    save(fig, "diffamp.svg")
    return dict(vp=vp, i1=i1, drop=i1 * rf, va=va, gain=rf / r["R1"])


def fig_follower():
    """R 100 kΩ at Rr position 100k: the current the PC computes from node B with and without the follower."""
    fe = _front()
    r_in, r_up, r_dn = fe.b
    v_th = fe.v_supply * r_dn / (r_up + r_dn)
    r_th = r_in + r_up * r_dn / (r_up + r_dn)
    R, rr, A = 100e3, 101300.0, 4.66
    deg = np.arange(360)
    va = A * np.sin(np.radians(deg))
    vb_f = va * rr / (R + rr)                                         # follower: nothing else on node B
    vb_n = (va / R + v_th / r_th) / (1 / R + 1 / rr + 1 / r_th)       # divider hung straight on node B
    i_true_n = (va - vb_n) / R
    fig, axs = plt.subplots(1, 2, figsize=(6.6, 2.7), gridspec_kw=dict(width_ratios=[1.35, 1]))
    ax = axs[0]
    ax.axhline(0, color=GRID, lw=0.6, zorder=0)
    ax.plot(deg, (va - vb_f) / R * 1e6, color=PART_RAMP[2], lw=3.6, label="กระแสจริงผ่าน DUT: มี follower")
    ax.plot(deg, vb_f / rr * 1e6, color=INK, lw=1.1, ls=(0, (3, 1.8)), label="V$_B$ / Rr: มี follower")
    ax.plot(deg, i_true_n * 1e6, color=S2, lw=1.1, ls=(0, (1.2, 1.4)), label="กระแสจริงผ่าน DUT: ไม่มี follower")
    ax.plot(deg, vb_n / rr * 1e6, color=S2, lw=1.4, label="V$_B$ / Rr: ไม่มี follower")
    ax.set_xlim(0, 360)
    ax.set_xticks([0, 90, 180, 270, 360])
    ax.set_xlabel("drive phase (องศา)")
    ax.set_ylabel("กระแส (µA)")
    ax.set_title("(ก) กระแสที่ PC คำนวณได้", fontsize=8.4, loc="left")
    ax.legend(loc="lower left", fontsize=6.6, handlelength=2.2, borderaxespad=0.2)
    ax.set_ylim(-36, 27)
    ax = axs[1]
    loop_axes(ax, 1.1)
    ax.plot((va - vb_f) / A, vb_f / A, color=INK, lw=1.4, label="มี follower")
    ax.plot((va - vb_n) / A, vb_n / A, color=S2, lw=1.4, label="ไม่มี follower")
    ax.set_xlabel("V / A")
    ax.set_ylabel("I·Rr / A")
    ax.set_title("(ข) signature ที่ได้", fontsize=8.4, loc="left")
    ax.legend(loc="upper left", fontsize=6.9, handlelength=1.8, borderaxespad=0.2)
    fig.tight_layout(w_pad=1.2)
    save(fig, "follower.svg")
    peak = np.argmax(va)
    return dict(v_th=v_th, r_th=r_th, i_true=i_true_n[peak] * 1e6, i_read=vb_n[peak] / rr * 1e6,
                i_follow=vb_f[peak] / rr * 1e6, offset_ua=float(np.mean(vb_n / rr) * 1e6),
                slope_n=float(np.polyfit(va - vb_n, vb_n, 1)[0]), slope_f=float(np.polyfit(va - vb_f, vb_f, 1)[0]))



# ================================================================== chapter 4: firmware
POLL_PERIOD_US = 400          # case1_frontend.ino SAMPLE_PERIOD_US: one (V, I) point every 400 µs
DMA_PAIR_US = 20              # case1_frontend_mf: 100,000 conversions/s, V and I alternate -> one pair per 20 µs


def fig_polldma():
    """Where the points land on a 1 kHz drive: polling every 400 µs against DMA pairs every 20 µs."""
    t = np.linspace(0, 2000, 2001)
    fig, axs = plt.subplots(1, 2, figsize=(6.9, 2.45), gridspec_kw=dict(width_ratios=[1.6, 1]))
    ax = axs[0]
    ax.plot(t, np.sin(2 * np.pi * t / 1000), color=GRID, lw=1.4, zorder=1)
    tp = np.arange(0, 2000, POLL_PERIOD_US) + 130.0
    td = np.arange(0, 2000, DMA_PAIR_US) + 10.0
    ax.plot(td, np.sin(2 * np.pi * td / 1000), "o", ms=2.4, color=S1, lw=0, label="DMA: ทุก 20 µs", zorder=2)
    ax.plot(tp, np.sin(2 * np.pi * tp / 1000), "D", ms=6.5, color=S2, mec="white", mew=0.8, lw=0,
            label="polling: ทุก 400 µs", zorder=3)
    ax.set_xlim(0, 2000)
    ax.set_xticks([0, 500, 1000, 1500, 2000])
    ax.set_ylim(-1.25, 1.55)
    ax.set_yticks([-1, 0, 1])
    ax.set_xlabel("เวลา (µs) ที่ 1 kHz (สองรอบ)")
    ax.set_ylabel("node A / A")
    ax.set_title("(ก) จุดที่ได้บนคลื่น 1 kHz", fontsize=8.4, loc="left")
    ax.legend(loc="upper center", ncol=2, fontsize=7.0, borderaxespad=0.2, handletextpad=0.3, columnspacing=1.0)
    ax = axs[1]
    rows = (("polling ที่ 50 Hz", 20000 / POLL_PERIOD_US, S2), ("polling ที่ 1 kHz", 1000 / POLL_PERIOD_US, S2),
            ("DMA ที่ 1 kHz", 1000 / DMA_PAIR_US, S1), ("DMA ที่ 1 Hz", 50, S1))
    y = np.arange(len(rows))[::-1]
    for yy, (lab, n, col) in zip(y, rows):
        ax.barh(yy, n, height=0.56, color=col)
        ax.text(n + 1.2, yy, ("%.1f" % n) if n % 1 else "%d" % n, va="center", fontsize=7.6, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=7.6)
    ax.set_xlim(0, 62)
    ax.set_xticks([0, 25, 50])
    ax.set_xlabel("จุดต่อรอบ")
    ax.set_title("(ข) จุดต่อรอบ", fontsize=8.4, loc="left")
    fig.tight_layout(w_pad=1.2)
    save(fig, "polldma.svg")
    return {r[0]: r[1] for r in rows}


ADC_CHAIN_CAPTURE = ("2026-11-27_mf1k_R1k.txt", "2026-11-27_mf1k_zero_ref_noDUT.txt", 1022.0)


def adc_chain():
    """One real point of the R 1 kΩ capture through every step, board side and PC side."""
    import reader
    cap_f, zero_f, rr = ADC_CHAIN_CAPTURE
    cap = reader.load_capture(os.path.join(REPO, "hardware/captures", cap_f))
    zero = reader.load_capture(os.path.join(REPO, "hardware/captures", zero_f))
    fe = reader.FrontEnd.from_meta(cap.meta)
    ca, cb = reader.zero_cal(zero, fe)
    ca, cb, drift = reader.ref_corrected(cap, ca, cb)
    k = int(np.argmax(cap.adc_v[:50]))                    # the first cycle's highest node A point
    vpc = cap.meta.get("vref", 3.3) / 4095
    out = dict(k=k, phase_deg=float(np.degrees(cap.phase[k])), drift=drift, rr=rr)
    for ch, counts, cal in (("a", cap.adc_v[k], ca), ("b", cap.adc_i[k], cb)):
        pin = float(cal.to_volts(counts))
        out[ch] = dict(counts=float(counts), mv=float(counts) * vpc * 1e3, off=float(cal.offset_counts), pin=pin,
                       node=float(fe.node_from_pin(pin, ch)), g=fe.gain_of(ch), voff=fe.offset_of(ch))
    out["V"] = out["a"]["node"] - out["b"]["node"]
    out["I_mA"] = out["b"]["node"] / rr * 1e3
    return out


def fig_adcchain():
    c = adc_chain()
    a, b = c["a"], c["b"]
    fig, ax = plt.subplots(figsize=(6.9, 3.05))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.3)
    ax.axis("off")
    W, H = 2.15, 1.05
    xs = (1.15, 3.6, 6.05, 8.5)
    top = ("ขา GPIO34\nแรงดันจริงที่ขา\n≈ %.3f V" % a["pin"],
           "ADC 12 บิต\nraw code 0–4095\n(ไม่ส่งออก)",
           "ตาราง eFuse\nraw → mV ตามค่าโรงงาน\n= %.1f mV" % a["mv"],
           "countsF\nmV × 4095 / 3300\n= %d counts" % a["counts"])
    bot = ("zero-cal + GPIO32\noffset %.1f counts\n(%d − %.1f) × 0.806 mV" % (a["off"], a["counts"], a["off"]),
           "แรงดันที่ขา\n= %.3f V" % a["pin"],
           "แปลงกลับเป็น node\n(%.3f − %.3f) / %.4f" % (a["pin"], a["voff"], a["g"]),
           "node A\n= %.2f V" % a["node"])
    ax.text(0.1, 4.12, "บน ESP32 (firmware)", fontsize=8.2, color=INK2, fontweight="bold")
    ax.text(9.9, 1.72, "บน PC (reader.py)", fontsize=8.2, color=INK2, fontweight="bold", ha="right")
    for x, t in zip(xs, top):
        _box(ax, x, 3.2, W, H, t, size=7.9)
    for x, t in zip(xs, bot):
        _box(ax, x, 1.0, W, H, t, size=7.9, ec=S1 if t.startswith("node A") else INK)
    for x0, x1 in zip(xs[:-1], xs[1:]):
        _arrow(ax, (x0 + W / 2 + 0.02, 3.2), (x1 - W / 2 - 0.02, 3.2))
        _arrow(ax, (x0 + W / 2 + 0.02, 1.0), (x1 - W / 2 - 0.02, 1.0))
    yb = 2.05
    ax.plot([xs[3], xs[3], xs[0], xs[0]], [3.2 - H / 2 - 0.02, yb, yb, 1.75], color=INK2, lw=1.0, zorder=1)
    _arrow(ax, (xs[0], 1.76), (xs[0], 1.0 + H / 2 + 0.02))
    ax.text(4.8, 2.3, "USB: หนึ่งแถวข้อมูล  adc_v_counts = %d,  adc_i_counts = %d" % (a["counts"], b["counts"]),
            fontsize=7.6, color=INK2, ha="center")
    save(fig, "adcchain.svg")
    return c



# ================================================================== chapter 5: reader.py
DRIFT_ZERO = "2026-11-27_mf1k_zero_ref_noDUT.txt"


def drift_rows():
    """Every real diode/LED capture on the 2026-11-27 zero-cal, in capture order: GPIO32 drift and node B
    while the part blocks (should be 0 V), with and without the correction (hardware/drift_run.burst_stats)."""
    import csv
    import reader
    sys.path.insert(0, os.path.join(REPO, "hardware"))
    import drift_run
    cdir = os.path.join(REPO, "hardware/captures")
    zero = reader.zero_cal(reader.load_capture(os.path.join(cdir, DRIFT_ZERO)))
    out = []
    for r in csv.DictReader(open(os.path.join(cdir, "labels.csv"))):
        if r["component"] in ("D", "LED") and r["zero_cal"] == DRIFT_ZERO:
            lines = open(os.path.join(cdir, r["file"])).read().splitlines()
            st = drift_run.burst_stats(lines, float(r["rr_ohm"]), zero)
            name = r["file"].replace("2026-11-27_mf1k_", "").replace(".txt", "").replace("D1N4148", "1N4148")
            out.append(dict(name=name.replace("_ser_", " + ").replace("_fwd_ref", ""), drift=st["ref_drift"],
                            raw_mv=st["rest_uncorrected_mv"], cor_mv=st["rest_mv"]))
    return out


def fig_drift():
    rows = drift_rows()
    fig, axs = plt.subplots(1, 2, figsize=(6.9, 2.7), gridspec_kw=dict(width_ratios=[1.55, 1]))
    ax = axs[0]
    x = np.arange(len(rows))
    ax.axhspan(-25, 25, color=GRID, alpha=0.55, lw=0, zorder=0)
    ax.axhline(0, color=MUTED, lw=0.8, zorder=1)
    for xx, r in zip(x, rows):
        ax.plot([xx, xx], [r["raw_mv"], r["cor_mv"]], color=BASE, lw=1.0, zorder=1)
    ax.plot(x, [r["raw_mv"] for r in rows], "o", ms=6, mfc="white", mec=S2, mew=1.5, lw=0, label="ไม่แก้", zorder=3)
    ax.plot(x, [r["cor_mv"] for r in rows], "o", ms=6, color=S1, lw=0, label="แก้ด้วย GPIO32", zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels([r["name"] for r in rows], rotation=35, ha="right", fontsize=7.0)
    ax.set_ylabel("node B ตอนไม่นำไฟ (mV)")
    ax.set_ylim(-30, 110)
    ax.text(0.35, -21, "แถบเทา: ±25 mV", fontsize=7.0, color=INK2, ha="left", va="bottom")
    ax.set_title("(ก) ควรเป็น 0 mV ทุกไฟล์", fontsize=8.4, loc="left")
    ax.legend(loc="upper right", fontsize=7.2, borderaxespad=0.2)
    ax = axs[1]
    d = np.array([r["drift"] for r in rows])
    u = np.array([r["raw_mv"] for r in rows])
    ax.plot(d, u, "o", ms=6, mfc="white", mec=S2, mew=1.5, lw=0, zorder=3)
    k = 1000 * (3.3 / 4095) / 0.08802                         # mV at node B per count of offset (ch D gain)
    xx = np.array([0, 10])
    ax.plot(xx, k * xx, **REF_LINE, zorder=1)
    ax.text(9.8, 30, "เส้นประ: %.1f mV\nต่อ count ของ GPIO32" % k, fontsize=7.0, color=INK2, ha="right", va="top")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 110)
    ax.set_xlabel("GPIO32 เลื่อนจากตอน zero-cal (count)")
    ax.set_ylabel("node B ไม่แก้ (mV)")
    ax.set_title("(ข) node B เลื่อนตาม GPIO32", fontsize=8.4, loc="left")
    fig.tight_layout(w_pad=1.4)
    save(fig, "drift.svg")
    return rows



# ================================================================== chapter 8: results
RESULTS = os.path.join(HERE, "results/2026-12-18")
REAL_PANELS = (("2026-11-27_1k_R988.txt", "R 988 Ω"), ("2026-11-27_1k_C100n.txt", "C 100 nF"),
               ("2026-11-27_1k_D1N4148_fwd.txt", "ไดโอด 1N4148"), ("2026-11-27_mf1k_LED_fwd_ref.txt", "LED"),
               ("2026-11-27_1k_open.txt", "ขาด (open)"), ("2026-11-27_1k_short.txt", "ช็อต (short)"),
               ("2026-11-27_1k_C100n_par_2k.txt", "C 100 nF ขนาน 2 kΩ"),
               ("2026-11-27_mf1k_LED_rev.txt", "LED กลับขั้ว"))   # the panels of hardware/plot_real_signatures.py


def fig_real():
    import verify
    import eval_real
    rows = {r["file"]: r for r in eval_real.load_labels()}
    fig, axs = plt.subplots(2, 4, figsize=(6.9, 3.9))
    out = {}
    for ax, (fname, title) in zip(axs.flat, REAL_PANELS):
        row = rows[fname]
        raw = eval_real.raw_for(row)
        sig = calibrate.calibrate(raw)
        verdict = verify.verify(raw)["verdict"]
        loop_axes(ax, 1.15)
        ax.plot(sig[:, 0], sig[:, 1], color=INK, lw=1.4)
        ax.set_title(title, fontsize=8.0, loc="left")
        status_tag(ax, 0.04, 0.9, verdict, size=6.6)
        ax.set_xticks([-1, 0, 1])
        ax.set_yticks([-1, 0, 1])
        ax.tick_params(labelsize=6.8)
        out[fname] = (row["health"], verdict)
    for ax in axs[1]:
        ax.set_xlabel("V / A", fontsize=7.6)
    for ax in axs[:, 0]:
        ax.set_ylabel("I·Rr / A", fontsize=7.6)
    fig.tight_layout(h_pad=0.6, w_pad=0.4)
    save(fig, "real_signatures.svg")
    return out


def read_eval_synth(path=os.path.join(RESULTS, "eval_synth.txt")):
    txt = open(path, encoding="utf-8").read()
    m = re.search(r"\[\[(\d+), (\d+)\], \[(\d+), (\d+)\]\]", txt)
    conf = np.array([[int(m.group(1)), int(m.group(2))], [int(m.group(3)), int(m.group(4))]])
    rec = []
    for mm in re.finditer(r"^\s+(R|C|L|D|LED|Z)\s+(\S+(?: -> GOOD)?)\s+([0-9.]+)\s+review ([0-9.]+)\s+\(n=(\d+)\)", txt, re.M):
        rec.append(dict(comp=mm.group(1), fault=mm.group(2).replace(" -> GOOD", ""), recall=float(mm.group(3)),
                        review=float(mm.group(4)), n=int(mm.group(5))))
    return conf, rec


def read_eval_flow():
    rows = []
    for f in ("eval_flow.txt", "eval_flow_nonlinear.txt"):
        for ln in open(os.path.join(RESULTS, f), encoding="utf-8"):
            m = re.match(r"(R|C|L|D|LED|Z) (\S+)\s+([0-9.]+)%\s+([0-9.]+)%\s+([0-9.]+)%\s+([0-9.]+)%", ln)
            if m and not (f == "eval_flow_nonlinear.txt" and any(r["comp"] == m.group(1) and r["fault"] == m.group(2)
                                                                    and r["src"] == f for r in rows)):
                rows.append(dict(comp=m.group(1), fault=m.group(2), right=float(m.group(3)), review=float(m.group(4)),
                                 wrong=float(m.group(5)), oor=float(m.group(6)), src=f))
    return [r for r in rows if r["src"] == "eval_flow.txt"]       # eval_flow.txt holds every class (seed 7)


def fig_confusion():
    import eval_real
    conf, _ = read_eval_synth()
    real = np.zeros((2, 2), int)
    for r in open(os.path.join(RESULTS, "eval_real.txt"), encoding="utf-8"):
        m = re.match(r"\S+\.txt\s+\S+\s+(good|faulty)\b.*?\s(GOOD|FAULTY)\s+[0-9.]+", r)
        if m:
            real[int(m.group(1) == "faulty"), int(m.group(2) == "FAULTY")] += 1
    fig, axs = plt.subplots(1, 2, figsize=(6.4, 2.55))
    for ax, M, title in ((axs[0], conf, "(ก) จำลอง: 7,200 ตัวที่ไม่เคยเห็น"), (axs[1], real, "(ข) capture จริง: %d ชิ้น" % real.sum())):
        tot = M.sum(1, keepdims=True)
        for a in range(2):
            for b in range(2):
                frac = M[a, b] / max(tot[a, 0], 1)
                ax.add_patch(plt.Rectangle((b, 1 - a), 1, 1, fc=S1 if a == b else (BAD_C if M[a, b] else "white"),
                                           alpha=0.12 + 0.75 * frac if a == b else (0.15 + 0.6 * frac if M[a, b] else 1),
                                           ec="white", lw=2))
                ax.text(b + 0.5, 1.5 - a, "%d\n(%.1f %%)" % (M[a, b], 100 * frac), ha="center", va="center",
                        fontsize=8.2, color="white" if (a == b and frac > 0.5) else INK)
        ax.set_xlim(0, 2)
        ax.set_ylim(0, 2)
        ax.set_xticks([0.5, 1.5])
        ax.set_xticklabels(["ตอบ GOOD", "ตอบ FAULTY"], fontsize=7.8)
        ax.set_yticks([1.5, 0.5])
        ax.set_yticklabels(["ของดี", "ของเสีย"], fontsize=7.8)
        ax.tick_params(length=0)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.set_title(title, fontsize=8.4, loc="left")
        ax.set_aspect("equal")
    fig.tight_layout(w_pad=2.0)
    save(fig, "confusion.svg")
    return dict(synth=conf.tolist(), real=real.tolist())


FAULT_SHORT = {"good": "ดี", "open": "ขาด", "short": "ช็อต", "esr": "ESR สูง", "leak": "รั่ว", "dcr": "DCR สูง",
               "shorted_turns": "ขดลวดลัด", "reversed": "กลับขั้ว", "degraded": "เสื่อม"}
COMP_SHORT = {"R": "R", "C": "C", "L": "L", "D": "ไดโอด", "LED": "LED", "Z": "ซีเนอร์"}


def fig_recall():
    _, rec = read_eval_synth()
    flow = read_eval_flow()
    soft = [r for r in rec if r["fault"] not in ("open", "short")]
    soft.sort(key=lambda r: r["recall"])
    fig, axs = plt.subplots(1, 2, figsize=(6.9, 3.6), gridspec_kw=dict(width_ratios=[1, 1.15]))
    ax = axs[0]
    y = np.arange(len(soft))
    ax.barh(y, [100 * r["recall"] for r in soft], color=PART_RAMP[1], height=0.6)
    for yy, r in zip(y, soft):
        ax.text(100 * r["recall"] + 0.05, yy, "%.1f" % (100 * r["recall"]), va="center", fontsize=6.8, color=INK2)
    ax.set_yticks(y)
    ax.set_yticklabels(["%s %s" % (COMP_SHORT[r["comp"]], FAULT_SHORT[r["fault"]]) for r in soft], fontsize=7.2)
    ax.set_xlim(97, 100.9)
    ax.set_xlabel("% ที่ตอบถูก (โมเดลอย่างเดียว)")
    ax.set_title("(ก) ทีละ fault (ไม่รวมขาด/ช็อต: 100 %)", fontsize=8.2, loc="left")
    ax = axs[1]
    flow = sorted(flow, key=lambda r: r["right"])
    y = np.arange(len(flow))
    left = np.zeros(len(flow))
    for key, col, lab in (("right", S1, "ถูก"), ("review", REV_C, "REVIEW"), ("oor", OOR_C, "OUT_OF_RANGE"),
                          ("wrong", INK, "ผิด")):
        vals = np.array([r[key] for r in flow])
        ax.barh(y, vals, left=left, color=col, height=0.6, label=lab)
        left += vals
    for yy, r in zip(y, flow):
        ax.text(101, yy, "%.1f" % r["right"], va="center", fontsize=6.8, color=INK2)
    ax.set_yticks(y)
    ax.set_yticklabels(["%s %s" % (COMP_SHORT[r["comp"]], FAULT_SHORT[r["fault"]]) for r in flow], fontsize=7.2)
    ax.set_xlim(0, 112)
    ax.set_xticks([0, 50, 100])
    ax.set_xlabel("% ของ 200 ชิ้นต่อคลาส (ผ่านการเลือกช่วงจริง)")
    ax.set_title("(ข) คำตอบสุดท้ายของเครื่อง", fontsize=8.2, loc="left")
    ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.42, 1.06), fontsize=6.6, handlelength=1.0,
              columnspacing=0.6, handletextpad=0.3)
    fig.tight_layout(w_pad=1.0)
    save(fig, "recall.svg")
    return dict(soft=soft, flow=flow)


SWEEP_1NF = os.path.join(REPO, "tools/sweep/2026-12-01_225056_R998")      # metered 988 Ω (adc_error research note)
SWEEP_ZERO = os.path.join(REPO, "hardware/captures/2026-12-01_mf1k_zero_ref_noDUT_1nF.txt")
SWEEP_METER = 988.0


def freq_sweep(trapezoid=True):
    import glob
    import reader
    sys.path.insert(0, os.path.join(REPO, "hardware"))
    import autorange
    zero = reader.zero_cal(reader.load_capture(SWEEP_ZERO))
    out = {}
    orig = reader.trapezoid_gain
    if not trapezoid:
        reader.trapezoid_gain = lambda meta: 1.0
    try:
        for f in sorted(glob.glob(os.path.join(SWEEP_1NF, "*Hz_*.txt"))):
            hz = float(os.path.basename(f).split("Hz")[0])
            raw = reader.frontend_to_raw(reader.load_capture(f), Rr=1022.0, cal_a=zero[0], cal_b=zero[1])
            out.setdefault(hz, []).append(100 * (abs(autorange.lockin_z(raw)) / SWEEP_METER - 1))
    finally:
        reader.trapezoid_gain = orig
    return {k: np.array(v) for k, v in sorted(out.items())}


def fig_freqerr():
    before, after = freq_sweep(False), freq_sweep(True)
    fig, ax = plt.subplots(figsize=(6.0, 2.6))
    ax.axhspan(-0.25, 0.25, color=GRID, alpha=0.6, lw=0)
    ax.axhline(0, color=BASE, lw=0.7)
    f = np.array(list(after))
    for d, mk, col, lab, dx in ((before, "o", PART_RAMP[2], "ก่อนชดเชยการเฉลี่ยคางหมู", 0.97),
                                (after, "o", INK, "reader.py ปัจจุบัน", 1.03)):
        m = np.array([d[k].mean() for k in f])
        ax.plot(f, m, color=col, lw=1.0, zorder=2)
        for k in f:
            ax.plot(np.full(len(d[k]), k * dx), d[k], mk, ms=3, color=col, alpha=0.6, lw=0, zorder=2)
        ax.plot(f, m, mk, ms=6.5, color=col, mfc=col if col == INK else "white", mec=col, mew=1.4, lw=0,
                label=lab, zorder=3)
    ax.annotate("%.2f %%" % before[1000.0].mean(), (1000, before[1000.0].mean()), xytext=(-30, -16),
                textcoords="offset points", fontsize=7.2, color=INK2)
    ax.annotate("%.2f %%" % after[333.3].mean(), (333.3, after[333.3].mean()), xytext=(8, -10),
                textcoords="offset points", fontsize=7.2, color=INK)
    ax.set_xscale("log")
    ax.set_xticks([1, 3, 10, 30, 100, 333, 1000])
    ax.set_xticklabels(["1", "3", "10", "30", "100", "333", "1k"])
    ax.set_ylim(-1.0, 0.45)
    ax.set_xlabel("ความถี่ขับ (Hz)")
    ax.set_ylabel("|Z| ต่างจากมิเตอร์ (%)")
    ax.text(1.05, 0.3, "แถบเทา: ±0.25 %", fontsize=7.0, color=INK2)
    ax.legend(loc="lower left", fontsize=7.2, borderaxespad=0.3)
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    save(fig, "freqerr.svg")
    return dict(before={k: float(v.mean()) for k, v in before.items()}, after={k: float(v.mean()) for k, v in after.items()})



# ================================================================== figures not drawn here
def fig_assets():
    """The photo and the pinout are repo files (docs/images/): copied. The schematic is drawn by the repo's
    hardware/sim/make_case1_schematic.py, run from a temporary copy so it writes there and not into the repo."""
    import shutil
    import subprocess
    import tempfile
    for name in ("case1_breadboard.jpg", "opa4134_pinout.svg"):
        shutil.copy(os.path.join(REPO, "docs/images", name), os.path.join(IMG, name))
        print("copied", name)
    try:
        import schemdraw  # noqa: F401   (not in requirements.txt on purpose, see the script's docstring)
    except ImportError:
        shutil.copy(os.path.join(REPO, "hardware/sim/case1_schematic.png"), os.path.join(IMG, "case1_schematic.png"))
        print("copied case1_schematic.png (the repo's own render; pip install schemdraw to draw it here)")
        return
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, "make_case1_schematic.py")
        shutil.copy(os.path.join(REPO, "hardware/sim/make_case1_schematic.py"), script)
        subprocess.run([sys.executable, script], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
        shutil.copy(os.path.join(tmp, "case1_schematic.png"), os.path.join(IMG, "case1_schematic.png"))
    print("drew case1_schematic.png")



CH1 = (fig_examples, fig_dataflow)
CH2 = (fig_divider, fig_ratio, fig_minmax, fig_rotation, fig_ellipse, fig_loadline,
       fig_gallery)
CH3 = (fig_ampdiv, fig_diffamp, fig_follower)
CH4 = (fig_polldma, fig_adcchain)
CH5 = (fig_drift,)
CH6 = (fig_resample, fig_features, fig_importance, fig_rf, fig_models)
CH7 = (fig_zf, fig_lockin, fig_autoflow, fig_flow, fig_judge)
CH8 = (fig_real, fig_kit, fig_confusion, fig_recall, fig_freqerr)


if __name__ == "__main__":
    os.makedirs(IMG, exist_ok=True)
    if "--only" in sys.argv:                       # python3 make_figures.py --only ch7
        for fn in {"ch1": CH1, "ch2": CH2, "ch3": CH3, "ch4": CH4, "ch5": CH5, "ch6": CH6, "ch7": CH7, "ch8": CH8, "assets": (fig_assets,)}[sys.argv[sys.argv.index("--only") + 1]]:
            fn()
        sys.exit(0)
    fig_assets()
    for fn in CH1 + CH2 + CH3 + CH4 + CH5 + CH6:
        fn()
    for fn in CH7 + CH8:
        fn()
