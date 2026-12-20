"""
live_dashboard.py — real-time screen for presenting the tester (`dash` in the board page).

  python3 tools/live_dashboard.py            # window; q closes it
  python3 tools/live_dashboard.py --once out.png   # draw once to a PNG (check without a screen)

Live: the serial pane writes every whole burst the board sends to tools/live_burst.txt; this
screen redraws from it about once a second: V-I loop, waveforms, lock-in value, the model and
the tester's answer at the Rr set in the board page (tools/board_settings.json). Same steps as
autorange's answer (reader -> verify -> autorange.judge), so a live answer reads like `auto`'s.
While `auto` or Enter runs, the board page pauses the serial pane: the screen says so, then
shows that measurement's result in the "ผลการวัด" panel and its history row.
The live answer is only right with the Rr jumper where the board page thinks it is: after
moving it by hand, type `rr <ohm>` in the board page (auto records its own moves).
"""
import argparse
import datetime
import json
import os
import pathlib
import sys
import time
import warnings

import numpy as np

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import show_last  # noqa: E402  (puts hardware/ and vi_ml/ on the path)
import calibrate  # noqa: E402
import demo_replay  # noqa: E402
import verify  # noqa: E402

LIVE = TOOLS / "live_burst.txt"
LAST = TOOLS / "last_capture.txt"
SETTINGS = TOOLS / "board_settings.json"
STALE_S = 3.0          # no new burst for this long past the burst's own length: paused or not connected
GAP_S = 0.5            # the firmware's pause between bursts
HISTORY = 6


def mtime(p):
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def burst_period(path):
    """Seconds from one live burst to the next, from its `# drive_freq_hz=` header: 4 cycles at
    1 Hz take 4 s, so a 3 s limit alone called every 1 Hz gap 'stopped' (2026-12-14)."""
    try:
        with open(path, errors="replace") as fh:
            head = fh.readline()
        f = dict(kv.split("=", 1) for kv in head.lstrip("# ").split() if "=" in kv)
        return float(f.get("burst_cycles", 32)) / float(f["drive_freq_hz"]) + GAP_S
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        return 0.0


def settings_rr():
    try:
        return float(json.loads(SETTINGS.read_text())["rr"])
    except (OSError, ValueError, KeyError):
        return 1022.0


def result_of(path, rr):
    """Everything the screen shows for one capture, or {'error': ...}."""
    try:
        raw, ml, ans, value, f_hz = show_last.analyse(path, rr)
        return {"raw": raw, "sig": calibrate.calibrate(raw), "ml": ml, "ans": ans, "value": value,
                "f": f_hz, "rr": rr}
    except Exception as e:          # a burst cut by plugging a part in, etc.: keep the screen up
        return {"error": f"{type(e).__name__}: {e}"}


RR_MAX = 101300.0     # the 100k jumper position in circuit


def hint(r):
    """What to do next, in Thai, when the live answer can't be the last word; else None.
    - open below Rr 100k: at Rr 1k a 1 Mohm draws ~5 uA, under the noise, like no part at all
      (2026-12-14 on the board): only `auto`, which re-measures at 100k, can tell them apart
    - OUT_OF_RANGE: another Rr / frequency would judge it (auto), unless judge says this board
      has nothing for it"""
    ans = r["ans"]
    if ans["range"] == "open" and r["rr"] < 0.95 * RR_MAX:
        return ("ไม่มีกระแสที่ Rr นี้: อาจเป็นวงจรเปิด หรือค่าสูงเกิน Rr นี้\n"
                "พิมพ์ auto ในช่อง board เพื่อยืนยัน")
    if ans["verdict"] == "OUT_OF_RANGE":
        if "nothing this board has" in ans["reason"]:
            return "ค่านี้อยู่นอกช่วงที่เครื่องตัดสินได้ (ตัวต้านทานประมาณ 55 Ω – 400 kΩ)"
        return "ชิ้นนี้ไม่เหมาะกับ Rr ตอนนี้: พิมพ์ auto ในช่อง board"
    return None


def rr_name(rr):
    """The jumper position an in-circuit Rr belongs to: 1022 -> 1k, 217.6 -> 220, 101300 -> 100k."""
    v = float(f"{rr:.2g}")
    for div, unit in ((1e6, "M"), (1e3, "k")):
        if v >= div:
            return f"{v / div:g}{unit}"
    return f"{v:g}"


def short_value(r):
    if "error" in r:
        return "อ่านไม่ได้"
    return r["value"].replace(" (series)", "")


class Dash:
    def __init__(self, fig):
        self.fig = fig
        self.live, self.live_t = None, 0.0
        self.last, self.last_t = None, mtime(LAST)      # measurements from before the screen opened don't count
        self.history = []
        self.seen_live = mtime(LIVE)
        self.stale_shown = None
        self.period = 0.0                                # one burst + gap at the live frequency
        self.rr_shown = None

    def poll(self):
        """Read whatever changed; True if the screen should be redrawn."""
        changed = False
        t = mtime(LIVE)
        if t and t != self.seen_live:
            self.seen_live = t
            self.live, self.live_t = result_of(LIVE, settings_rr()), t
            self.period = burst_period(LIVE)
            changed = True
        t = mtime(LAST)
        if t and t != self.last_t and time.time() - t > 0.5:     # let the writer finish
            self.last_t = t
            rr, _ = show_last.capture_rr(LAST, None)
            self.last = result_of(LAST, rr)
            self.last["when"] = datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S")
            self.history.insert(0, self.last)
            del self.history[HISTORY:]
            changed = True
        rr = settings_rr()
        if rr != self.rr_shown:                          # `rr 100k` typed on the board page
            self.rr_shown = rr
            changed = True
        stale = (time.time() - self.live_t) > STALE_S + 1.5 * self.period
        if stale != self.stale_shown:
            self.stale_shown = stale
            changed = True
        return changed

    # ------------------------------------------------------------------ drawing
    def draw(self):
        fig = self.fig
        fig.clf()
        gs = fig.add_gridspec(3, 3, width_ratios=[1.15, 1, 1], height_ratios=[1, 1, 0.62],
                              wspace=0.25, hspace=0.45, left=0.05, right=0.98, top=0.9, bottom=0.04)
        r = self.live if self.live and "error" not in self.live else None
        stale = self.stale_shown

        if not self.live_t:
            status, colour = "ยังไม่มีข้อมูลสด: กด Enter ในช่อง serial ให้เชื่อมต่อบอร์ด", "#8A5A00"
        elif stale:
            age = time.time() - self.live_t
            status, colour = (f"หยุดรับข้อมูลสด {age:.0f} s (กำลังวัดด้วย auto / Enter หรือช่อง serial ไม่ได้เชื่อมต่อ)",
                              "#8A5A00")
        else:
            status, colour = "สด: อัปเดตทุก burst จากบอร์ด", "#1D6A43"
            if self.period > 2:
                status += f" (ความถี่ต่ำ: ทุก ~{self.period:.0f} s)"
        fig.text(0.05, 0.955, "AI Electronic Components Tester", fontsize=20, fontweight="bold", color="#14213D")
        fig.text(0.98, 0.955, status, fontsize=12, color=colour, ha="right")
        # nothing in a capture shows Rr: a jumper on 1k with the settings on 100k read 100k as 9.7 Mohm
        fig.text(0.43, 0.955, f"Rr ที่ตั้งไว้: {rr_name(self.rr_shown or settings_rr())}", fontsize=20,
                 fontweight="bold", color="#14213D", ha="center",
                 bbox=dict(boxstyle="round,pad=0.3", fc="#FFF4D6", ec="#8A5A00", lw=1.5))

        # V-I loop
        ax = fig.add_subplot(gs[0:2, 0])
        ax.axhline(0, color="#d6d9de", lw=0.8)
        ax.axvline(0, color="#d6d9de", lw=0.8)
        if r:
            ax.plot(r["sig"][:, 0], r["sig"][:, 1], color="#9aa3ae" if stale else "#2A6FCB", lw=2.6)
        ax.set_xlim(-1.15, 1.15)
        ax.set_ylim(-1.15, 1.15)
        ax.set_aspect("equal", "box")
        ax.set_xlabel("V / A  (แรงดันคร่อมชิ้นส่วน)", fontsize=11)
        ax.set_ylabel("I · Rr / A  (กระแส)", fontsize=11)
        ax.set_title("V-I signature (สด)", fontsize=14)

        # waveforms
        axw = fig.add_subplot(gs[0, 1:])
        if r:
            raw, A, rr = r["raw"], r["raw"]["A"], r["rr"]
            deg = np.degrees(raw["phase"])
            axw.scatter(deg, raw["v"] / A, s=3, color="#2A6FCB", label="V / A")
            axw.scatter(deg, raw["i"] * rr / A, s=3, color="#E8743B", label="I · Rr / A")
            axw.legend(loc="upper right", fontsize=10, frameon=False, markerscale=4)
            axw.set_title(f"สัญญาณจากบอร์ด: {len(deg)} จุด, {r['f']:.4g} Hz, Rr {rr:g} Ω, A {A:.2f} V",
                          fontsize=12)
        else:
            axw.set_title("สัญญาณจากบอร์ด", fontsize=12)
        axw.set_xlim(0, 360)
        axw.set_xticks([0, 90, 180, 270, 360])
        axw.set_ylim(-1.1, 1.1)
        axw.set_xlabel("drive phase (องศา)")
        axw.grid(True, color="#eceef1")

        self.panel(fig.add_subplot(gs[1, 1]), "ตอนนี้ (สด)", self.live, dim=stale)
        self.panel(fig.add_subplot(gs[1, 2]), "ผลการวัด (auto / Enter) ล่าสุด"
                   + (f"  {self.last['when']}" if self.last else ""), self.last, dim=False)
        self.table(fig.add_subplot(gs[2, :]))

    def panel(self, ax, title, r, dim):
        ax.axis("off")
        ax.text(0, 1.0, title, fontsize=13, color="#5F6B7D", va="top", transform=ax.transAxes)
        if r is None:
            ax.text(0, 0.78, "ยังไม่มี", fontsize=13, color="#9aa3ae", va="top", transform=ax.transAxes)
            return
        if "error" in r:
            ax.text(0, 0.78, "อ่านข้อมูลชุดนี้ไม่ได้", fontsize=13, color="#8A5A00", va="top", transform=ax.transAxes)
            ax.text(0, 0.62, r["error"][:70], fontsize=9, color="#5F6B7D", va="top", transform=ax.transAxes)
            return
        ans, ml, v = r["ans"], r["ml"], r["ans"]["verdict"]
        ink = "#9aa3ae" if dim else "#14213D"
        ax.text(0, 0.82, r["value"], fontsize=13, color=ink, va="top", transform=ax.transAxes)
        if ans["range"] not in ("open", "nonlinear"):
            ax.text(0, 0.68, f"|Z|/Rr = {ans['ratio']:.2f}  (ตัดสินได้ 0.25–4)", fontsize=11, color=ink,
                    va="top", transform=ax.transAxes)
        kind = f", ชนิด {ml['type']}" if v == "GOOD" else ""
        ax.text(0, 0.55, f"โมเดล: {ml['verdict']} (p_faulty {verify.p_faulty(ml):.2f}){kind}", fontsize=11,
                color=ink, va="top", transform=ax.transAxes)
        ax.text(0, 0.40, v, fontsize=30, fontweight="bold", va="top", transform=ax.transAxes,
                color="#9aa3ae" if dim else demo_replay.COLOURS[v])
        ax.text(0, 0.12, f"{demo_replay.VERDICT_TH[v]}: {demo_replay.why(ans)}", fontsize=10, color=ink,
                va="top", transform=ax.transAxes, wrap=True)
        if v != "GOOD":
            what = {"open": "วงจรเปิด", "short": "ช็อต"}.get(ans["range"], "ไม่ได้ตอบ GOOD")
            ax.text(0, -0.04, f"ไม่แสดงชนิด: เครื่องเห็น{what} (โมเดลชนิดเรียนจากของดีเท่านั้น)", fontsize=9,
                    color="#5F6B7D", va="top", transform=ax.transAxes)
        h = hint(r)
        if h:
            ax.text(0, -0.17, h, fontsize=11, fontweight="bold", color="#8A5A00", va="top",
                    transform=ax.transAxes)

    def table(self, ax):
        ax.axis("off")
        ax.text(0, 1.0, "ประวัติการวัดในรอบนี้ (ล่าสุดอยู่บน)", fontsize=12, color="#5F6B7D", va="top",
                transform=ax.transAxes)
        if not self.history:
            ax.text(0, 0.72, "ยังไม่มี: วัดด้วย auto หรือ Enter ในช่อง board", fontsize=11, color="#9aa3ae",
                    va="top", transform=ax.transAxes)
            return
        cols = [0.0, 0.1, 0.24, 0.6]
        for k, h in enumerate(self.history):
            y = 0.76 - k * 0.135
            v = h["ans"]["verdict"] if "error" not in h else "-"
            cells = [h["when"], f"{h['f']:.4g} Hz, Rr {h['rr']:g}" if "error" not in h else "",
                     short_value(h), v]
            for x, c in zip(cols, cells):
                ax.text(x, y, c, fontsize=11, va="top", transform=ax.transAxes,
                        color=demo_replay.COLOURS.get(c, "#14213D"), fontweight="bold" if c == v else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--once", metavar="PNG", help="draw once to this file and exit")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    import matplotlib
    if args.once:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": demo_replay.pick_font(), "axes.unicode_minus": False,
                         "axes.edgecolor": "#c3c8d0", "xtick.color": "#5F6B7D", "ytick.color": "#5F6B7D"})
    fig = plt.figure(figsize=(15, 8.6), facecolor="#FCFCFA")
    dash = Dash(fig)
    if args.once:
        dash.seen_live = 0.0
        dash.last_t = 0.0
        dash.poll()
        dash.draw()
        fig.savefig(args.once, dpi=100, facecolor=fig.get_facecolor())
        print("saved", args.once)
        return 0
    try:
        fig.canvas.manager.set_window_title("AI Components Tester — live")
    except AttributeError:
        pass

    def tick():
        if dash.poll():
            dash.draw()
            fig.canvas.draw_idle()

    fig.canvas.mpl_connect("key_press_event", lambda e: plt.close(fig) if e.key in ("q", "escape") else None)
    dash.poll()
    dash.draw()
    timer = fig.canvas.new_timer(interval=300)
    timer.add_callback(tick)
    timer.start()
    plt.show()
    return 0


if __name__ == "__main__":
    sys.exit(main())
