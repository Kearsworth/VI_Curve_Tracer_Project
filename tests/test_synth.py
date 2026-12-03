"""synth.py: what the training data must get right about the board and the parts (2026-12-02)."""
import os
import sys

import numpy as np
import pytest

import synth

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hardware"))
G = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)


@pytest.mark.parametrize("vf, n", [(0.25, 1.0), (0.32, 1.0), (0.38, 1.2), (0.45, 1.4), (0.7, 2.0), (3.2, 3.0)])
@pytest.mark.parametrize("rs", [0.0, 800.0])
def test_loadline_solution_obeys_the_circuit(vf, n, rs):
    # the old Newton solver gave Schottky diodes (low Vf, n ~1) currents up to 6 A from a ~5 mA circuit
    A, rtot = 5.0, 1000.0 + rs
    vs = A * np.sin(G)
    cur = lambda vd: synth._diode(vd, synth._Is_for_vf(vf, n), n)
    vd = synth._solve_loadline(vs, rtot, cur)
    i, _ = cur(vd)
    assert np.max(np.abs(vs - vd - rtot * i)) < 1e-5
    assert np.max(i) <= A / rtot


@pytest.mark.parametrize("rtot", [1000.0, 1e5])
def test_loadline_solution_for_zeners_with_a_leak(rtot):
    vs = 4.65 * np.sin(G)
    Is = synth._Is_for_vf(0.7, 1.8)
    cur = lambda vd: (lambda I, dI: (I + vd / 5e3, dI + 1 / 5e3))(*synth._zener(vd, Is, 1.8, 3.0, 0.1))
    vd = synth._solve_loadline(vs, rtot, cur)
    i, _ = cur(vd)
    assert np.max(np.abs(vs - vd - rtot * i)) < 1e-5 and np.max(np.abs(i)) <= 4.65 / rtot


def _z(v, i):
    e = np.exp(-1j * G)
    return complex(np.mean(v * e) / np.mean(i * e))


@pytest.mark.parametrize("comp", ["C", "L"])
def test_every_label_is_visible_where_the_part_is_measured(comp):
    # a fault must show at the frequency auto-range picks for the faulty part; a C whose ESR swamps
    # its reactance there reads as a good resistor, which no shape can call faulty
    rng = np.random.default_rng(7)
    for fault in [None] + [f for f in synth.FAULTS[comp] if f not in ("open", "short")]:
        for _ in range(150):
            v, i, Rr, F, value = synth._linear_ideal(comp, fault, rng, 4.65, G)
            z = _z(v, i)
            assert abs(np.degrees(np.angle(z))) >= synth.REACTIVE_MIN_DEG, (comp, fault, F, z)
            if comp == "C":
                df = z.real / -z.imag
                assert (df <= synth.GOOD_C_DF_MAX) if fault is None else (df >= synth.FAULT_C_DF_MIN)
            else:
                q = z.imag / z.real
                assert (q >= synth.GOOD_L_Q_MIN) if fault is None else (q <= synth.FAULT_L_Q_MAX)


def test_cycles_match_what_autorange_captures():
    import autorange
    for f in synth.TEST_FREQS_HZ:
        assert synth.cycles_for(f) == autorange.cycles_for(f)


def _noise_counts_on_b(raw):
    """Per-point noise left on node B after the fundamental and 4 harmonics, in ADC counts."""
    b = raw["i"] * raw["Rr"]
    ph = raw["phase"]
    X = np.column_stack([np.ones_like(ph)] + [g(k * ph) for k in range(1, 6) for g in (np.cos, np.sin)])
    coef, *_ = np.linalg.lstsq(X, b, rcond=None)
    return np.std(b - X @ coef) / synth.HW["node_lsb_v"]


def _noise_at(f, rng, n=20):
    """Node-B noise of good capacitors that auto-range measures at drive frequency f."""
    out = []
    while len(out) < n:
        s = synth.generate_sample("C", "good", rng)
        if abs(s["F"] - f) / f < 1e-6:
            out.append(_noise_counts_on_b(s))
    return np.array(out)


def test_noise_falls_with_frequency_like_the_board():
    # 1 nF board, 2026-12-01 sweep: 9 / 5.6 / 3.3 / 2.3 / 2.0 / 1.8 / 1.7 counts per point at
    # M = 1 / 3 / 11 / 33 / 101 / 333 / 1000 (firmware averages M ADC pairs per point), i.e.
    # sqrt(9^2/M + 1.7^2); synth used 3-14 counts at every frequency. The middle frequency and the
    # floor keep a noise that is zero, or that falls as 1/M instead of 1/sqrt(M), from passing.
    rng = np.random.default_rng(3)
    hi = [_noise_counts_on_b(synth.generate_sample("R", "good", rng)) for _ in range(40)]
    mid = _noise_at(1000 / 33, rng)
    lo = _noise_at(1.0, rng)
    assert 2.5 < np.median(hi) < 15, np.median(hi)
    assert 1.2 < np.median(mid) < 3.6, np.median(mid)          # 1/M would give ~0.3 + floor
    assert 0.8 < lo.min() and lo.max() < 3.5, (lo.min(), lo.max())


def test_tester_range_replans_from_a_reading_that_missed():
    # a 50 uF C read at Rr 1k gives a few % of signal at 1 kHz; noise can make it look resistive.
    # The tester (and so synth) then plans from the next reading instead of trusting the first
    p = {"C": 50e-6, "esr": 0.5}
    true = lambda f: synth._z_linear("C", p, f)
    calls = []

    def measure(f, rr):
        calls.append((f, rr))
        return complex(abs(true(f)), 0.0) if len(calls) == 1 else true(f)   # first reading: angle lost

    F, Rr = synth.tester_range(measure)
    r = abs(true(F)) / Rr
    assert synth.RANGE_BAND[0] <= r <= synth.RANGE_BAND[1], (F, Rr, r, calls)
    assert (F, Rr) == synth.auto_range(true)


def test_high_esr_c_that_reads_as_a_resistor_at_1khz_stays_there():
    # review 2026-12-02: synth used to pick F from the true Z at every frequency (an oracle); the
    # tester reads 1 kHz only, sees a 58.6 ohm resistor and measures it there
    p = {"C": 451e-6, "esr": 58.6}
    F, Rr = synth.tester_range(lambda f, rr: synth._z_linear("C", p, f))
    assert F == 1000.0 and not synth.visible_at("C", "esr", synth._z_linear("C", p, F))


def test_zener_current_is_anchored_at_the_datasheet_point():
    # review 2026-12-02: the reverse branch gave 1 nA at -Vz, so 1 mA sat 0.54-0.89 V deeper than Vz
    Is = synth._Is_for_vf(0.7, 1.8)
    for vz, nvt in [(2.4, 0.04), (3.3, 0.15), (3.9, 0.25)]:
        i_vz, _ = synth._zener(np.array([-vz]), Is, 1.8, vz, nvt)
        i_0, _ = synth._zener(np.array([0.0]), Is, 1.8, vz, nvt)
        assert abs(i_vz[0] + synth.ZENER_IZT) < 1e-7 and abs(i_0[0]) < 1e-15
    assert synth.zener_ir_max(2.7) == pytest.approx(75e-6) and synth.zener_ir_max(3.0) == pytest.approx(50e-6)


def _reverse_current_at_1v(v, i):
    order = np.argsort(v)
    return -np.interp(-1.0, v[order], i[order])


def test_zener_labels_follow_the_datasheet_leakage():
    # good: total reverse current at 1 V (knee tail + parallel leak) within IR max; leak: >= 3x and >= 100 uA
    rng = np.random.default_rng(5)
    for health in ("good", "faulty"):
        n = 0
        while n < 60:
            v, i, fault, Rr, F, vz = synth.generate_ideal("Z", health, rng, A=4.65)
            if health == "faulty" and fault != "leak":
                continue
            n += 1
            ir = _reverse_current_at_1v(v, i)
            if fault is None:
                assert ir <= synth.zener_ir_max(vz) * 1.02, (vz, ir)
            else:
                assert ir >= max(3 * synth.zener_ir_max(vz), 1e-4) * 0.98, (vz, ir)


@pytest.mark.parametrize("comp, fault, z", [("C", "esr", complex(-10, 0)), ("C", None, complex(10, 100)),
                                            ("C", None, complex(-10, -100)), ("L", "dcr", complex(10, -100)),
                                            ("L", None, complex(0, -100)), ("L", None, complex(-100, 1))])
def test_visible_at_rejects_what_no_c_or_l_can_be(comp, fault, z):
    assert synth.visible_at(comp, fault, z) is False


def test_drive_amplitude_covers_the_board():
    lo, hi = synth.HW["A_range"]
    assert lo < 4.62 and 4.66 < hi       # measured 4.62-4.66 V, 2026-11-27..12-02
