#!/usr/bin/env python3
"""Board page for the ESP32 DevKit V1: capture + verify and upload. With --serial: the serial pane.

Board page (python3 tools/board_page.py; on Windows: .venv\\Scripts\\python tools\\board_page.py,
docs/RUN_ON_WINDOWS.md section 9):
  Enter            capture N drive cycles (the board is reset with an RTS pulse and the
                   capture starts at its `# drive_freq_hz=...` settings line, so reader.py
                   knows the front end), then run hardware/reader.py --verify
                   on it in a new process, so edits to calibrate/features/models apply at once.
                   If the serial pane holds the port, it is paused for the capture and resumed after.
  auto             hardware/autorange.py: measure at 1 kHz, pick the drive frequency and Rr that
                   make the part's loop readable (asks you to move the Rr jumper if needed),
                   capture there and verify. Needs firmware case1_frontend_mf.
  sweep <ohm>|short  hardware/freq_sweep.py: the DUT at all 7 drive frequencies (an R against
                   its meter value, or a jumper: channel B vs A). Needs case1_frontend_mf.
  rr <ohm>         sense resistor actually plugged in (frontend mode)
  mode frontend    standalone front end: adc_v = node A, adc_i = node B
  mode loopback    DAC wired straight to the ADC pins
  cycles <n>       drive cycles per capture
  up <sketch>      compile + upload with tools/upload.sh, e.g.  up stage1_frontend
  mon              print what the board sends until Ctrl+C (also into tools/board-serial.log)
  heldout <cmd>    hardware/heldout.py: status | check | collect [--only ID,..] [--take N] | score
                   (docs/PLAN.md section 8; collect pauses the serial pane like auto)
  port <dev>       use this port; `port auto` finds the board by USB vendor ID
  Ctrl+D           quit

Serial pane (python3 tools/board_page.py --serial): connects at start, prints one line per burst
  (rows received / expected; "broken" means bytes were lost) and every line that isn't burst data.
  `mon` in the board page prints every raw byte instead. If the board goes silent for ~5 s while
  connected, the pane reopens the port, then resets the board if that brings nothing.
  Ctrl+C  release the port      Enter  connect again      Ctrl+D  quit
  tools/upload.sh and the board page's capture release and resume it by themselves.

Files, also read by the Claude panes:
  tools/last_capture.txt   raw lines of the last capture
                           (replay: python3 hardware/reader.py --file tools/last_capture.txt --verify ...)
  tools/board.log          settings, summary and verdict of every capture
  tools/board-serial.log   lines from the last `mon` (or serial-pane) connection
"""
import codecs
import datetime
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

# Run on the repo's .venv: it trains the models (the tests pane), so loading them with another
# Python's scikit-learn warns and may misread them (2026-12-01: anaconda's 1.6.1 vs .venv's 1.9.1).
_VENV = pathlib.Path(__file__).resolve().parent.parent / ".venv"
if (_VENV / "bin" / "python").exists() and pathlib.Path(sys.prefix).resolve() != _VENV.resolve():
    os.execv(str(_VENV / "bin" / "python"), [str(_VENV / "bin" / "python"), *sys.argv])

if os.name == "nt":
    os.system("")    # turn on ANSI colours in the Windows console

try:
    import readline  # noqa: F401  (arrow-up history for input())
except ImportError:
    pass

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    print("pyserial not found: run .venv/bin/pip install pyserial, then start again")
    sys.exit(3)

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
READER = ROOT / "hardware" / "reader.py"
UPLOAD = TOOLS / "upload.sh"
AUTORANGE = ROOT / "hardware" / "autorange.py"
SWEEP = ROOT / "hardware" / "freq_sweep.py"
LAST = TOOLS / "last_capture.txt"
ZERO = TOOLS / "zero_capture.txt"   # no-DUT capture: reader.py --zero (ADC offset per channel)
LOG = TOOLS / "board.log"
LAST_META = TOOLS / "last_capture.json"   # the Rr of last_capture.txt, for `show`
LIVE = TOOLS / "live_burst.txt"           # the serial pane's latest whole burst, for `dash`
LIVE_MAX_LINES = 200000                   # a burst is <= ~1700 rows; anything longer is junk
SERIAL_LOG = TOOLS / "board-serial.log"
SETTINGS = TOOLS / "board_settings.json"
SERIAL_LOG_MAX = 20 * 1024 * 1024   # the capture sketches stream ~90 kB/s

BAUD = 921600          # every sketch in firmware/esp32 uses this
TIMEOUT_S = 15.0
# CP2102 (DevKit V1) first, then other common USB-UART bridges and Espressif native USB.
USB_VIDS = (0x10C4, 0x1A86, 0x0403, 0x303A)

HELP = """\
  Enter         capture + verify (resets the board;
                the serial pane pauses meanwhile)
  auto          pick drive frequency + Rr for the part, then
                verify (needs firmware case1_frontend_mf)
  sweep <ohm>   read an R at all 7 drive frequencies vs its
                meter value (sweep 988); sweep short: the jumper
  samepin P1|P2 both ADC pins on one divider output: 333/1000/91 Hz
                x 5 bursts (docs/NEXT_BOARD_SESSION.md); order
                P1, P2, P1, then hardware/same_pin.py
  drift <min>   one burst a minute for <min> minutes with an
                LED forward (or no DUT): node B at rest must
                stay within +/-25 mV (hardware/drift_run.py)
  heldout status|collect|score   the held-out test (docs/PLAN.md
                section 8): collect asks for each planned part,
                measures it like auto and shows only the value
  dash          live screen for presenting: redraws every burst
                (serial pane connected), plus each auto / Enter
  show          the tester's screen (V-I loop, value, answer)
                for the last capture, in its own window
  rr <ohm>      Rr plugged in, e.g. rr 1000, rr 10k
  mon           show what the board prints (Ctrl+C stops)
  zero          last capture (taken with NO DUT) becomes the
                zero-cal for every later capture; zero off
  mode frontend | mode loopback
  cycles <n>    drive cycles per capture
  up <sketch>   compile + upload, e.g. up stage1_frontend
  port <dev>    or: port auto
  Ctrl+D        quit
Results: tools/board.log, raw lines: tools/last_capture.txt"""

GREEN, RED, YELLOW, BOLD, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[0m"

DEFAULTS = {"mode": "frontend", "rr": 1022.0, "cycles": 4, "port": "auto"}   # rr: the 1k position, as autorange.load_rr


def load_settings():
    try:
        return {**DEFAULTS, **json.loads(SETTINGS.read_text())}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(s):
    try:
        SETTINGS.write_text(json.dumps(s))
    except OSError:
        pass


def tmux(*args):
    return subprocess.run(["tmux", *args], capture_output=True, text=True)


def tmux_pane(option, value=None):
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return
    tmux("set-option", "-p", "-t", pane, *(["-u", option] if value is None else [option, value]))


def serial_pane_holding():
    """Pane id of the serial pane in this tmux session while it holds the port, else None."""
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return None
    out = tmux("list-panes", "-s", "-t", pane, "-F", "#{@serial_on} #{pane_id}").stdout
    for row in out.splitlines():
        flag, _, pid = row.partition(" ")
        if flag == "1" and pid != pane:
            return pid
    return None


def pause_serial_pane():
    """Ask the serial pane to release the port (Ctrl+C). Returns its pane id to resume, or None."""
    pid = serial_pane_holding()
    if not pid:
        return None
    tmux("send-keys", "-t", pid, "C-c")
    for _ in range(30):
        if tmux("display", "-p", "-t", pid, "#{@serial_on}").stdout.strip() != "1":
            break
        time.sleep(0.1)
    time.sleep(0.2)   # let the port close
    return pid


def resume_serial_pane(pid):
    if pid:
        tmux("send-keys", "-t", pid, "Enter")


def show_role(s, note=""):
    rr = f"Rr={s['rr']:g} ohm  " if s["mode"] == "frontend" else ""
    tmux_pane("@role", f"board  {s['mode']}  {rr}{s['cycles']} cycles{note}")


def find_port(s):
    if s["port"] != "auto":
        return s["port"]
    ports = list_ports.comports()
    for vid in USB_VIDS:
        for p in ports:
            if p.vid == vid:
                return p.device
    return None


def phase_of(line):
    """Drive phase of a data row `index,t_us,phase_rad,adc_v,adc_i`, or None."""
    parts = line.split(",")
    if len(parts) != 5:
        return None
    try:
        return float(parts[2])
    except ValueError:
        return None


META_KEY = "# drive_freq_hz="    # the settings line every capture sketch prints
META_WAIT_S = 4.0                 # case1_frontend_1k needs ~1.5 s after reset before its first one


def reset_board(ser):
    """Reset the DevKit through its auto-reset circuit (EN low while RTS is asserted and DTR
    isn't), then drop stale bytes. Opening the port alone does NOT reset it on this Mac: the
    2026-11-27 capture began mid-stream with no settings line, so reader.py fell back to the
    standalone front end and Case 1 volts came out ~2.5x too small (A = 1.87 V)."""
    ser.dtr = False
    ser.rts = True
    time.sleep(0.1)
    ser.rts = False
    time.sleep(0.05)
    ser.reset_input_buffer()


def read_cycles(port, cycles):
    """Reset the board, skip to its settings line, then read until `cycles` full drive cycles
    have passed. Returns (lines, wraps). Bulk reads, not readline(): byte-by-byte reading
    couldn't keep up with the 1 kHz firmware and the CP2102's buffer overflowed (repeated
    64-byte packets, NULs)."""
    lines, wraps, last = [], 0, None
    with serial.Serial(port, BAUD, timeout=0.2) as ser:
        reset_board(ser)
        t0 = time.monotonic()
        deadline = t0 + TIMEOUT_S
        seen_meta, buf = False, b""
        while time.monotonic() < deadline:
            chunk = ser.read(ser.in_waiting or 1)
            if not chunk:
                continue
            buf += chunk
            *complete, buf = buf.split(b"\n")
            for k, raw in enumerate(complete):
                line = raw.decode("ascii", "replace").rstrip("\r")
                if not seen_meta:
                    if line.startswith(META_KEY):
                        seen_meta = True
                    elif time.monotonic() - t0 < META_WAIT_S:
                        continue
                    else:
                        seen_meta = True
                        lines.append(f"# warning: no settings line within {META_WAIT_S:.0f} s "
                                     "(board not reset?)")
                lines.append(line)
                ph = phase_of(line)
                if ph is None:
                    continue
                if last is not None and last - ph > math.pi:
                    wraps += 1
                    if wraps > cycles:   # same stop rule as reader.parse_capture(max_cycles=...)
                        rest = b"\n".join(complete[k + 1:] + [buf])   # lines not looked at yet
                        return lines + _burst_line(ser, rest, lines), wraps
                last = ph
    return lines, wraps


def _burst_line(ser, buf, lines):
    """Keep reading (without keeping data rows) until this burst's `# burst=` line arrives:
    case1_frontend_mf puts the offset reference (`ref_counts=`) there, and reader.py needs it
    to cancel the offset drift since the zero capture. [] if it doesn't come in time."""
    hz = 1000.0
    for ln in lines:
        if ln.startswith(META_KEY):
            try:
                hz = float(ln.split()[1].split("=")[1])
            except (IndexError, ValueError):
                pass
    deadline = time.monotonic() + 2.0 + 35.0 / max(hz, 0.5)
    while time.monotonic() < deadline:
        *complete, buf = buf.split(b"\n")
        for raw in complete:
            line = raw.decode("ascii", "replace").rstrip("\r")
            if line.startswith("# burst="):
                return [line]
        buf += ser.read(ser.in_waiting or 1)
    return []


def colour_verdict(text):
    # the tester's final answer (reader.py prints "=> REVIEW (ok): ..." from autorange.judge in
    # front-end mode) wins over the model's own verdict in the printed dict
    final = next((ln[3:].split()[0] for ln in text.splitlines() if ln.startswith("=> ")), None)
    if final is None:
        final = next((v for v in ("GOOD", "FAULTY") if f"'verdict': '{v}'" in text), None)
    if final is None:
        return None
    return f"{BOLD}{ {'GOOD': GREEN, 'FAULTY': RED}.get(final, YELLOW) }{final}{RESET}"


def capture(s):
    port = find_port(s)
    if not port:
        print("[board not found: check the USB cable, or set it with: port COM5 (Windows) or port /dev/cu.usbserial-XXXX]")
        return
    paused = pause_serial_pane()
    print(f"[capturing {s['cycles']} cycles from {port} ...]", flush=True)
    show_role(s, "  CAPTURING")
    try:
        lines, wraps = read_cycles(port, s["cycles"])
    except (serial.SerialException, OSError) as e:
        print(f"[cannot open {port}: {e}]\n[an upload or Arduino IDE may hold it: wait, then press Enter]")
        return
    finally:
        show_role(s)
        resume_serial_pane(paused)

    LAST.write_text("\n".join(lines) + "\n")
    note_capture_rr(s["rr"])
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = f"== {stamp}  {s['mode']}  " + (f"Rr={s['rr']:g} ohm  " if s["mode"] == "frontend" else "") \
        + f"{s['cycles']} cycles  {len(lines)} lines  port {port}"

    if wraps < 2:
        msg = (f"only {wraps} phase wrap(s) in {TIMEOUT_S:.0f} s: is a capture sketch running "
               f"(stage1_frontend / dual_core_loopback)? Use `mon` to see what the board prints.")
        print(f"{YELLOW}{msg}{RESET}")
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"{header}\n{msg}\n\n")
        return

    cmd = [sys.executable, str(READER), "--file", str(LAST), "--cycles", str(s["cycles"]), "--verify"]
    cmd += ["--frontend", "--rr", f"{s['rr']:g}"] if s["mode"] == "frontend" else ["--loopback"]
    if s["mode"] == "frontend" and ZERO.exists():
        cmd += ["--zero", str(ZERO)]
    # UTF-8 both ways: on Windows the child would print in the console code page (cp874 has no µ/Ω)
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    text = (out.stdout + out.stderr).rstrip()
    print(text)
    verdict = colour_verdict(text)
    if verdict:
        print(f"=> {verdict}")
    elif out.returncode != 0:
        print(f"{YELLOW}[reader.py failed (exit {out.returncode}): raw lines kept in tools/last_capture.txt]{RESET}")
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"{header}\n{text}\n\n")


def note_capture_rr(rr):
    """tools/last_capture.json: the Rr tools/last_capture.txt was taken at, for `show` (nothing in
    a capture shows Rr, and `rr` may be typed after it)."""
    try:
        LAST_META.write_text(json.dumps({"rr": rr, "mtime": LAST.stat().st_mtime}))
    except OSError:
        pass


def show(s):
    """The tester's screen for the last capture, in its own window: the board page stays usable."""
    if not LAST.exists():
        print("nothing measured yet: Enter or auto first")
        return
    if s["mode"] != "frontend":
        print("show needs: mode frontend")
        return
    subprocess.Popen([sys.executable, str(TOOLS / "show_last.py")], cwd=ROOT)
    print("[show: opening the screen for the last capture (q closes it)]")


def dash(s):
    """The real-time screen (tools/live_dashboard.py) in its own window; it reads the bursts the
    serial pane receives, so the serial pane must be connected."""
    open_now = subprocess.run(["pgrep", "-f", "live_dashboard.py"], capture_output=True,
                              text=True).stdout.split() if shutil.which("pgrep") else []
    if open_now:     # two windows redrawing every burst slowed the Mac until serial lost bytes
        print(f"[dash: already open (pid {', '.join(open_now)}): use that window, "
              "or close it with q and type dash again]")
        return
    if not os.environ.get("TMUX_PANE"):
        print("[dash: no serial pane here: the window redraws after each Enter / auto]")
    elif not serial_pane_holding():
        print("[dash: the serial pane isn't connected: press Enter there, or nothing will move]")
    subprocess.Popen([sys.executable, str(TOOLS / "live_dashboard.py")], cwd=ROOT)
    print("[dash: opening the live screen (q closes it)]")


def rr_name(rr):
    """The jumper position an in-circuit Rr belongs to: 1022 -> 1k, 217.6 -> 220, 101300 -> 100k."""
    v = float(f"{rr:.2g}")
    for div, unit in ((1e6, "M"), (1e3, "k")):
        if v >= div:
            return f"{v / div:g}{unit}"
    return f"{v:g}"


def confirm_rr(s):
    """Ask where the Rr jumper really is before `auto`: nothing in a capture shows Rr, so a jumper on 1k
    with the settings on 100k read a 100k part as 9.7 Mohm (2026-12-14). True to go on."""
    try:
        typed = input(f"Rr jumper on {rr_name(s['rr'])} ({s['rr']:g} ohm)?  Enter = yes, "
                      "or type where it is (e.g. 100k), q = cancel: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if typed in ("", "y", "yes"):
        return True
    if typed == "q":
        return False
    try:
        val = float(typed.replace("k", "e3").replace("m", "e6"))
    except ValueError:
        print("not a value: auto cancelled")
        return False
    sys.path.insert(0, str(ROOT / "hardware"))
    from autorange import snap_rr
    s["rr"] = snap_rr(val)
    save_settings(s)
    show_role(s)
    print(f"Rr = {s['rr']:g} ohm")
    return True


def autorange(s):
    if s["mode"] != "frontend":
        print("auto needs: mode frontend")
        return
    if not confirm_rr(s):
        return
    paused = pause_serial_pane()
    show_role(s, "  AUTORANGE")
    cmd = [sys.executable, str(AUTORANGE), "--rr", f"{s['rr']:g}"]
    if s["port"] != "auto":
        cmd += ["--port", s["port"]]
    try:
        subprocess.run(cmd, cwd=ROOT)            # interactive: it may ask you to move the Rr jumper
    except KeyboardInterrupt:
        print("\n[auto stopped]")
    finally:
        s["rr"] = load_settings()["rr"]          # autorange writes the Rr it left connected
        if LAST.exists() and time.time() - LAST.stat().st_mtime < 5:
            note_capture_rr(s["rr"])             # the final capture was taken at that Rr
        show_role(s)
        resume_serial_pane(paused)


def zero_problem(max_age_min=15, max_b_std=30):
    """Why tools/last_capture.txt can't be a zero-cal, or None. Two mistakes it catches: `zero`
    typed without a fresh capture (2026-12-01: an LED capture from days before became the
    zero-cal), and a DUT left plugged in. With no DUT no current flows, so node B (adc_i_counts)
    stays flat: std ~9-10 counts on the 2026-11-27 zero captures, ~105 on an LED."""
    age = (time.time() - LAST.stat().st_mtime) / 60
    if age > max_age_min:
        return f"the last capture is {age:.0f} min old (from {datetime.datetime.fromtimestamp(LAST.stat().st_mtime):%Y-%m-%d %H:%M})"
    b = [float(r.split(",")[4]) for r in LAST.read_text().splitlines()
         if r[:1].isdigit() and r.count(",") >= 4]
    if len(b) < 50:
        return f"the last capture has only {len(b)} sample lines"
    mean = sum(b) / len(b)
    std = (sum((x - mean) ** 2 for x in b) / len(b)) ** 0.5
    if std > max_b_std:
        return f"node B swings (std {std:.0f} counts, no-DUT is ~10): a DUT or jumper seems plugged in"
    return None


def sweep(s, arg):
    """hardware/freq_sweep.py at every drive frequency: `sweep 988` (an R's meter value) or `sweep short`."""
    if s["mode"] != "frontend":
        print("sweep needs: mode frontend")
        return
    if arg == "short":
        what = ["--short"]
    elif arg.lower() in ("samepin p1", "samepin p2"):
        # both ADC pins on one divider output (hardware/same_pin.py analyses the folders);
        # --short only picks the table: GPIO35 against GPIO34 on the same signal
        what = ["--short", "--freqs", "333.3,1000,90.91", "--bursts", "5",
                "--label", "samepin_" + arg.split()[1].upper()]
    else:
        try:
            what = ["--ref", f"{float(arg.lower().replace('k', 'e3').replace('m', 'e6')):g}"]
        except ValueError:
            print("usage: sweep <the R's meter value, ohm> (e.g. sweep 988) | sweep short")
            return
    paused = pause_serial_pane()
    show_role(s, "  SWEEP")
    cmd = [sys.executable, str(SWEEP), "--rr", f"{s['rr']:g}"] + what
    if s["port"] != "auto":
        cmd += ["--port", s["port"]]
    try:
        subprocess.run(cmd, cwd=ROOT)
    except KeyboardInterrupt:
        print("\n[sweep stopped]")
    finally:
        show_role(s)
        resume_serial_pane(paused)


def drift(s, arg):
    """hardware/drift_run.py: the long offset-drift test, `drift 30` = 30 bursts a minute apart."""
    if s["mode"] != "frontend" or not arg.isdigit() or int(arg) < 1:
        print("usage: drift <minutes>  (mode frontend; an LED forward or no DUT; zero-cal taken first)")
        return
    paused = pause_serial_pane()
    show_role(s, f"  DRIFT {arg} min")
    cmd = [sys.executable, str(ROOT / "hardware" / "drift_run.py"), "--minutes", arg, "--rr", f"{s['rr']:g}"]
    if s["port"] != "auto":
        cmd += ["--port", s["port"]]
    try:
        subprocess.run(cmd, cwd=ROOT)
    except KeyboardInterrupt:
        print("\n[drift stopped]")
    finally:
        show_role(s)
        resume_serial_pane(paused)


def heldout(s, arg):
    """hardware/heldout.py: `heldout status`, `heldout collect --only C-01 --take 2`, `heldout score`.
    freeze stays a shell command: it locks the models for the held-out test, once."""
    words = arg.split()
    if not words or words[0] not in ("status", "check", "collect", "score"):
        print("usage: heldout status | check | collect [--only C-01,C-02] [--take 2] | score")
        return
    cmd = [sys.executable, str(ROOT / "hardware" / "heldout.py")] + words
    if words[0] != "collect":
        subprocess.run(cmd, cwd=ROOT)
        return
    if s["mode"] != "frontend":
        print("heldout collect needs: mode frontend")
        return
    if s["port"] != "auto":
        cmd += ["--port", s["port"]]
    paused = pause_serial_pane()
    show_role(s, "  HELDOUT")
    try:
        subprocess.run(cmd, cwd=ROOT)            # interactive: asks for each part and for jumper moves
    except KeyboardInterrupt:
        print("\n[heldout stopped]")
    finally:
        s["rr"] = load_settings()["rr"]          # heldout writes the Rr it left connected
        show_role(s)
        resume_serial_pane(paused)


def serial_role(note):
    tmux_pane("@role", f"serial  {note}")


def write_live(lines):
    """Replace tools/live_burst.txt with one whole burst (meta line ... `# burst=` line), atomically,
    so the dashboard never reads half a burst."""
    try:
        tmp = LIVE.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n")
        os.replace(tmp, LIVE)
    except OSError:
        pass


DATA_ROW = re.compile(r"^\d+,\d+,[\d.]+,\d+,\d+$")    # one sample row of case1_frontend_mf
BURST_KEYS = ("drive_freq_hz=", "ref_counts=", "lut_size=", "burst=")   # pieces of burst headers


def burst_summary(head, rows, trailer):
    """One line for a whole burst in place of its ~1600 raw rows (the serial pane printing
    ~90 kB/s into tmux made the Mac fall behind and the USB-serial chip drop bytes, 2026-12-14)."""
    f = dict(kv.split("=", 1) for kv in (head + " " + trailer).replace("#", " ").split() if "=" in kv)
    good = sum(1 for r in rows if DATA_ROW.match(r))
    expect = f.get("lines", "?")
    line = (f"burst {f.get('burst', '?')}  {float(f.get('drive_freq_hz', 'nan')):g} Hz  "
            f"rows {good}/{expect}  ovf {f.get('ovf', '?')}  timeouts {f.get('timeouts', '?')}  "
            f"ref {f.get('ref_counts', '?')}")
    broken = len(rows) - good
    missing = int(expect) - good if expect.isdigit() else 0
    if broken or missing:
        line += (f"  << {max(missing, 0)} missing, {broken} broken: bytes lost on the USB link "
                 "(the reader skips them)")
    return line


SILENT_S = 5.0     # no byte for this long (+3 bursts' time) while connected: the link is stuck


def burst_seconds(head):
    """Drive time of one burst from a `# drive_freq_hz=` line: 32 cycles at 1 Hz take 32 s, and
    the watchdog must not call that silence."""
    try:
        f = dict(kv.split("=", 1) for kv in head[1:].split() if "=" in kv)
        return float(f.get("burst_cycles", 32)) / float(f["drive_freq_hz"])
    except (KeyError, ValueError, ZeroDivisionError):
        return 32.0


def revive(ser, port, stage, quiet):
    """The board went silent with the port still open (2026-12-14 12:47: losses grew for a minute,
    then nothing; the process sat in select). First reopen the port (clears a stuck USB-serial
    driver); if that brings nothing, reset the board (it restarts at 1 kHz, 32 cycles)."""
    if stage == 0:
        print(f"[no data for {quiet:.0f} s: reopening the port]", flush=True)
        ser.close()
        time.sleep(0.3)
        ser = serial.Serial(port, BAUD, timeout=0.2)
    elif stage == 1:
        print("[still nothing: resetting the board (it restarts at 1 kHz)]", flush=True)
        reset_board(ser)
    elif stage == 2:
        print("[the board sends nothing even after a reset: check its USB cable and power, "
              "then Ctrl+C and Enter]", flush=True)
    return ser


def monitor(s, again="press Enter to connect again", raw=False):
    """Read the board until Ctrl+C. Every byte goes to board-serial.log and each finished burst to
    live_burst.txt. The screen gets every byte with raw=True (`mon`), else one line per burst
    plus any line that is not burst data (boot messages, replies)."""
    port = find_port(s)
    if not port:
        print("[board not found: check the USB cable, then press Enter]")
        return
    try:
        ser = serial.Serial(port, BAUD, timeout=0.2)
    except (serial.SerialException, OSError) as e:
        print(f"[cannot open {port}: {e}]\n[an upload or Arduino IDE may hold it: press Enter to try again]")
        return
    print(f"[connected to {port} at {BAUD}: Ctrl+C releases the port]", flush=True)
    tmux_pane("@serial_on", "1")
    serial_role(f"connected {port}  (Ctrl+C releases)")
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    written = 0
    pending, burst = "", None     # partial line; lines of the burst being received
    stray = 0                     # data lines seen outside a burst (not printed)
    last_rx, stage = time.monotonic(), 0    # silence watchdog: 0 reopen, 1 reset, 2 say so, 3 wait
    burst_s = 0.032               # one burst's length at the last header (1 kHz, 32 cycles)
    try:
        with SERIAL_LOG.open("w", encoding="utf-8") as log:
            while True:
                chunk = ser.read(ser.in_waiting or 1)
                if not chunk:
                    quiet = time.monotonic() - last_rx
                    if quiet > SILENT_S + 3 * burst_s:
                        ser = revive(ser, port, stage, quiet)
                        stage, last_rx = min(stage + 1, 3), time.monotonic()
                    continue
                last_rx, stage = time.monotonic(), 0
                text = dec.decode(chunk)
                if raw:
                    sys.stdout.write(text)
                    sys.stdout.flush()
                *done, pending = (pending + text).split("\n")
                for ln in done:
                    ln = ln.rstrip("\r").replace("\x00", "")
                    if ln.startswith("# drive_freq_hz="):
                        burst_s = burst_seconds(ln)
                        if not raw and stray:
                            print(f"[{stray} data line(s) outside a burst skipped]", flush=True)
                        stray = 0
                        burst = [ln]
                    elif burst is not None:
                        burst.append(ln)
                        if (not raw and re.search("[A-Za-z]", ln) and not ln.startswith("#")
                                and not any(k in ln for k in BURST_KEYS)):
                            print(ln[:200], flush=True)     # e.g. a reset's boot text mid-burst
                        if ln.startswith("# burst="):
                            write_live(burst)
                            if not raw:
                                print(burst_summary(burst[0], burst[1:-1], ln), flush=True)
                            burst = None
                        elif len(burst) > LIVE_MAX_LINES:
                            burst = None
                    elif not raw:
                        if (DATA_ROW.match(ln) or not ln.strip()
                                or any(k in ln for k in BURST_KEYS)):
                            stray += 1          # a burst joined midway, or bytes mangled in transit
                        else:
                            print(ln[:200], flush=True)
                if written < SERIAL_LOG_MAX:
                    log.write(text)
                    written += len(text)
                    if written >= SERIAL_LOG_MAX:
                        log.write("\n[log full: later lines were not saved]\n")
    except KeyboardInterrupt:
        print(f"\n[port released: {again}]")
    except (serial.SerialException, OSError):
        print(f"\n[board disconnected: {again}]")
    finally:
        ser.close()
        tmux_pane("@serial_on", None)
        serial_role("released: Enter connects")


def serial_main():
    print("Serial pane: Ctrl+C releases the port, Enter connects again, Ctrl+D quits")
    monitor(load_settings())          # connect straight away
    while True:
        try:
            input()
        except KeyboardInterrupt:
            print("[not connected: the port is free]")
            continue
        except EOFError:
            return
        monitor(load_settings())      # re-read so `port ...` set in the board page applies


def upload(sketch):
    if not sketch:
        print("usage: up <sketch folder or name>, e.g. up stage1_frontend")
        return
    if not UPLOAD.exists() or not shutil.which("bash"):
        print("[up: tools/upload.sh is the owner's Mac script: upload with Arduino IDE "
              "(docs/RUN_ON_WINDOWS.md section 7)]")
        return
    subprocess.run(["bash", str(UPLOAD), sketch], cwd=ROOT)


def handle(cmd, s):
    word, _, arg = cmd.partition(" ")
    arg = arg.strip()
    # board_settings.json is where the Rr jumper is: auto, heldout and collect.py record every move
    # there as it happens (collect.py from another shell), so read it before each command, or this
    # page would capture with an old Rr and write the old value back (2026-12-10 review)
    s["rr"] = load_settings()["rr"]
    if word == "":
        capture(s)
    elif word == "mon":
        if serial_pane_holding():
            print("the serial pane holds the port: its output is there")
            return
        monitor(s, again="back to board>", raw=True)   # Ctrl+C returns here; the lines go to board-serial.log
        show_role(s)
        return
    elif word == "up":
        upload(arg)
    elif word == "auto":
        autorange(s)
    elif word == "show":
        show(s)
    elif word == "dash":
        dash(s)
    elif word == "sweep":
        sweep(s, arg)
    elif word == "drift":
        drift(s, arg)
    elif word == "heldout":
        heldout(s, arg)
        return
    elif word == "samepin":
        if arg.upper() not in ("P1", "P2"):
            print("usage: samepin P1 | samepin P2  (both ADC pins on that divider output)")
            return
        sweep(s, f"samepin {arg}")
    elif word == "rr":
        try:
            typed = float(arg.lower().replace("k", "e3").replace("m", "e6"))
        except ValueError:
            print("usage: rr <ohm>, e.g. rr 1000 or rr 10k")
            return
        # `rr 10k` is the 10k position, 10290 ohm in circuit: every value read would be 2.9 % off
        sys.path.insert(0, str(ROOT / "hardware"))
        from autorange import snap_rr
        s["rr"] = snap_rr(typed)
        print(f"Rr = {s['rr']:g} ohm" + (f" (the {arg} position, as measured in circuit)" if s["rr"] != typed else ""))
    elif word == "zero":
        if arg == "off":
            ZERO.unlink(missing_ok=True)
            print("zero-cal off: captures use the ideal ADC (~2 V error on node B)")
        elif not LAST.exists():
            print("no capture yet: unplug the DUT, press Enter, then type zero")
        elif (why := zero_problem()):
            print(f"{YELLOW}zero-cal NOT changed: {why}\n"
                  f"unplug the DUT, press Enter on an empty line (wait for the capture), then type zero{RESET}")
        else:
            ZERO.write_text(LAST.read_text())
            print(f"zero-cal = last capture -> {ZERO.name} (it must have had NO DUT plugged in)")
        return
    elif word == "mode" and arg in ("frontend", "loopback"):
        s["mode"] = arg
        print(f"mode = {arg}")
    elif word == "cycles" and arg.isdigit() and int(arg) >= 1:
        s["cycles"] = int(arg)
        print(f"cycles = {arg}")
    elif word == "port" and arg:
        s["port"] = arg
        print(f"port = {arg}" + (f" (now {find_port(s)})" if arg == "auto" else ""))
    elif word in ("help", "h", "?"):
        print(HELP)
    else:
        print(f"unknown command {cmd!r}: type help")
        return
    save_settings(s)
    show_role(s)


def main():
    s = load_settings()
    show_role(s)
    print("Board page: Enter = capture + verify, help = all commands, Ctrl+D = quit")
    print(f"mode {s['mode']}, Rr {s['rr']:g} ohm, {s['cycles']} cycles, port {s['port']}")
    while True:
        try:
            cmd = input("board> ").strip()
        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            print()
            return
        try:
            handle(cmd, s)
        except KeyboardInterrupt:
            print("\n[stopped]")


if __name__ == "__main__":
    serial_main() if "--serial" in sys.argv[1:] else main()
